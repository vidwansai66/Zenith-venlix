"""Portable Offline GSM Gateway call controller service."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from gateway.hardware import (
    GatewayHealthStatus,
    GsmGatewayHardware,
    OfflineTtsEngine,
    SimulatedGsmGatewayHardware,
    SimulatedTtsEngine,
)
from gateway.protocol import EmergencyGatewayPayload, decrypt_ble_frame


@dataclass
class GatewayCallSession:
    gateway_call_id: str
    request_id: str
    hospital_number: str
    language: str
    voice_script: str
    status: str = "received"
    ack_sent: bool = True
    playback_confirmed: bool = False
    auto_disconnected: bool = False
    error_message: Optional[str] = None
    events: List[str] = field(default_factory=list)
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def transition(self, next_status: str, error: Optional[str] = None) -> None:
        self.status = next_status
        self.updated_at = datetime.now(timezone.utc).isoformat()
        if next_status == "playback_completed":
            self.playback_confirmed = True
        if next_status == "disconnected" and self.playback_confirmed:
            self.auto_disconnected = True
        if error:
            self.error_message = error
        self.events.append(next_status)

    def to_status_dict(self) -> Dict[str, Any]:
        return {
            "gateway_call_id": self.gateway_call_id,
            "request_id": self.request_id,
            "hospital_number": self.hospital_number,
            "language": self.language,
            "status": self.status,
            "ack_sent": self.ack_sent,
            "playback_confirmed": self.playback_confirmed,
            "auto_disconnected": self.auto_disconnected,
            "error_message": self.error_message,
            "events": list(self.events),
            "updated_at": self.updated_at,
        }


class OfflineGsmGatewayService:
    """Executes offline emergency voice calls over a hardware-independent GSM interface."""

    def __init__(
        self,
        hardware: Optional[GsmGatewayHardware] = None,
        tts: Optional[OfflineTtsEngine] = None,
        gateway_id: str = "medshield-gw-sim-01",
        shared_ble_key: Optional[bytes] = None,
    ) -> None:
        self._lock = threading.Lock()
        self.hardware = hardware or SimulatedGsmGatewayHardware(gateway_id=gateway_id)
        self.tts = tts or SimulatedTtsEngine()
        self.gateway_id = gateway_id
        self.shared_ble_key = shared_ble_key or b"medshield-dev-ble-key-32bytes!!!"
        self.ble_connected = True
        self._sessions_by_req: Dict[str, GatewayCallSession] = {}

    def get_health(self) -> GatewayHealthStatus:
        status = self.hardware.get_health()
        status.connected = self.ble_connected
        return status

    def handle_encrypted_ble_frame(self, frame: Dict[str, str]) -> Dict[str, Any]:
        if not self.ble_connected:
            raise ConnectionError("Bluetooth connection to GSM gateway is disconnected.")
        data = decrypt_ble_frame(frame, self.shared_ble_key, self.gateway_id)
        payload = EmergencyGatewayPayload.from_dict(data)
        return self.process_emergency_call(payload)

    def process_emergency_call(self, payload: EmergencyGatewayPayload) -> Dict[str, Any]:
        if not payload.user_initiated:
            raise ValueError("Gateway call requires explicit user tap (user_initiated=True).")
        if not payload.request_id.strip():
            raise ValueError("Unique request_id is required.")

        with self._lock:
            existing = self._sessions_by_req.get(payload.request_id)
            if existing is not None:
                out = existing.to_status_dict()
                out["duplicate_prevented"] = True
                return out

            session = GatewayCallSession(
                gateway_call_id=f"gwcall-{uuid.uuid4().hex[:10]}",
                request_id=payload.request_id,
                hospital_number=payload.hospital_number,
                language=payload.language,
                voice_script=payload.voice_script,
                events=["received"],
            )
            self._sessions_by_req[payload.request_id] = session

        health = self.hardware.initialize_modem()
        if not health.sim_ready:
            session.transition("no_sim", health.error_reason or "SIM card not ready.")
            return {**session.to_status_dict(), "duplicate_prevented": False}
        if not health.network_registered or not health.voice_service_ready:
            session.transition(
                "no_network",
                health.error_reason or "Cellular voice service unavailable.",
            )
            return {**session.to_status_dict(), "duplicate_prevented": False}

        if not self.tts.supports_language(payload.language):
            session.transition(
                "tts_unsupported_language",
                f"Offline TTS unavailable for {payload.language}.",
            )
            return {**session.to_status_dict(), "duplicate_prevented": False}

        wav_bytes = self.tts.synthesize_wav(payload.voice_script, payload.language)
        session.transition("dialing")

        dial_result = self.hardware.dial_voice_call(payload.hospital_number)
        if dial_result != "answered":
            session.transition(dial_result, f"Call did not connect ({dial_result}).")
            return {**session.to_status_dict(), "duplicate_prevented": False}

        session.transition("answered")
        session.transition("playing_message")
        played = self.hardware.play_audio_to_call(wav_bytes)
        if not played:
            self.hardware.hangup_call()
            session.transition("playback_failed", "TTS audio playback failed before completion.")
            return {**session.to_status_dict(), "duplicate_prevented": False}

        session.transition("playback_completed")
        self.hardware.hangup_call()
        session.transition("disconnected")
        return {**session.to_status_dict(), "duplicate_prevented": False}
