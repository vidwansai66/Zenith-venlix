"""Hardware-independent GSM modem & offline TTS abstractions + SIM7600 & Mock adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class GatewayHealthStatus:
    connected: bool
    gateway_id: str
    hardware_model: str
    sim_ready: bool
    network_registered: bool
    voice_service_ready: bool
    signal_rssi_dbm: Optional[int]
    battery_percent: Optional[int]
    operator_name: Optional[str] = None
    audio_path: str = "unconfigured"
    error_reason: Optional[str] = None


class OfflineTtsEngine(ABC):
    name: str = "base_tts"

    @abstractmethod
    def supports_language(self, language: str) -> bool: ...

    @abstractmethod
    def synthesize_wav(self, text: str, language: str) -> bytes: ...


class GsmGatewayHardware(ABC):
    hardware_name: str = "abstract_gsm"

    @abstractmethod
    def initialize_modem(self) -> GatewayHealthStatus: ...

    @abstractmethod
    def get_health(self) -> GatewayHealthStatus: ...

    @abstractmethod
    def dial_voice_call(self, phone_number: str) -> str:
        """Dial phone_number and return call outcome (answered, busy, no_answer, rejected, network_failure)."""
        ...

    @abstractmethod
    def play_audio_to_call(self, wav_bytes: bytes) -> bool:
        """Route synthesized WAV into active cellular call uplink; return True only when full playback completes."""
        ...

    @abstractmethod
    def hangup_call(self) -> None: ...


class Sim7600GatewayAdapter(GsmGatewayHardware):
    """Hardware-independent AT-command + configurable audio path adapter for SIM7600G-H HAT.

    Supports either USB Audio Class ('usb_uac') or onboard codec / PCM ('pcm_codec')
    without hardcoding board-specific audio assumptions.
    """

    hardware_name = "sim7600g_h"

    def __init__(
        self,
        serial_port: str = "/dev/ttyUSB2",
        audio_path: str = "usb_uac",
        at_transport: Optional[Callable[[str], str]] = None,
    ) -> None:
        self.serial_port = serial_port
        self.audio_path = audio_path
        self._at_transport = at_transport

    def _send_at(self, cmd: str) -> str:
        if self._at_transport is None:
            raise RuntimeError(f"No physical SIM7600 serial transport attached on {self.serial_port}.")
        return self._at_transport(cmd)

    def initialize_modem(self) -> GatewayHealthStatus:
        self._send_at("AT")
        cpin = self._send_at("AT+CPIN?")
        sim_ready = "READY" in cpin
        creg = self._send_at("AT+CREG?")
        net_ok = (",1" in creg) or (",5" in creg)
        cops = self._send_at("AT+COPS?")
        if self.audio_path == "pcm_codec":
            self._send_at("AT+CHFA=1")
        return GatewayHealthStatus(
            connected=True,
            gateway_id="gw-sim7600",
            hardware_model=self.hardware_name,
            sim_ready=sim_ready,
            network_registered=net_ok,
            voice_service_ready=sim_ready and net_ok,
            signal_rssi_dbm=None,
            battery_percent=None,
            operator_name=cops.strip() or None,
            audio_path=self.audio_path,
        )

    def get_health(self) -> GatewayHealthStatus:
        return self.initialize_modem()

    def dial_voice_call(self, phone_number: str) -> str:
        resp = self._send_at(f"ATD{phone_number};")
        if "BUSY" in resp:
            return "busy"
        if "NO CARRIER" in resp or "ERROR" in resp:
            return "network_failure"
        if "NO ANSWER" in resp:
            return "no_answer"
        return "answered"

    def play_audio_to_call(self, wav_bytes: bytes) -> bool:
        if not wav_bytes:
            return False
        raise RuntimeError("Physical audio-device playback requires Raspberry Pi ALSA/PCM hardware.")

    def hangup_call(self) -> None:
        self._send_at("AT+CHUP")


class SimulatedTtsEngine(OfflineTtsEngine):
    name = "simulated_offline_tts"
    SUPPORTED = {
        "english",
        "hinglish",
        "hindi_script",
        "telugu_script",
        "tenglish",
        "marathi_script",
        "bengali_script",
    }

    def supports_language(self, language: str) -> bool:
        return language in self.SUPPORTED

    def synthesize_wav(self, text: str, language: str) -> bytes:
        if not self.supports_language(language):
            raise ValueError(f"Unsupported offline TTS language: {language}")
        # Minimal valid RIFF/WAV header for deterministic mock testing (no audio hardware required)
        return b"RIFF" + len(text.encode("utf-8")).to_bytes(4, "little") + b"WAVEfmt "


class SimulatedGsmGatewayHardware(GsmGatewayHardware):
    """Deterministic mock GSM gateway hardware for offline testing without physical hardware."""

    hardware_name = "simulated_gsm_gateway"

    def __init__(
        self,
        *,
        gateway_id: str = "medshield-gw-sim-01",
        sim_ready: bool = True,
        network_registered: bool = True,
        battery_percent: int = 84,
        dial_outcome: str = "answered",
        playback_succeeds: bool = True,
    ) -> None:
        self.gateway_id = gateway_id
        self.sim_ready = sim_ready
        self.network_registered = network_registered
        self.battery_percent = battery_percent
        self.dial_outcome = dial_outcome
        self.playback_succeeds = playback_succeeds
        self.calls_dialed = 0
        self.playback_completed_count = 0
        self.hangup_count = 0
        self.in_call = False
        self.hung_up_before_playback = False

    def initialize_modem(self) -> GatewayHealthStatus:
        return self.get_health()

    def get_health(self) -> GatewayHealthStatus:
        voice_ready = self.sim_ready and self.network_registered
        err = None
        if not self.sim_ready:
            err = "SIM card not detected or locked."
        elif not self.network_registered:
            err = "Cellular network not registered."
        return GatewayHealthStatus(
            connected=True,
            gateway_id=self.gateway_id,
            hardware_model=self.hardware_name,
            sim_ready=self.sim_ready,
            network_registered=self.network_registered,
            voice_service_ready=voice_ready,
            signal_rssi_dbm=-71 if self.network_registered else None,
            battery_percent=self.battery_percent,
            operator_name="Simulated-IN" if self.network_registered else None,
            audio_path="simulated_pcm",
            error_reason=err,
        )

    def dial_voice_call(self, _phone_number: str) -> str:
        self.calls_dialed += 1
        if not self.sim_ready or not self.network_registered:
            return "network_failure"
        if self.dial_outcome == "answered":
            self.in_call = True
        return self.dial_outcome

    def play_audio_to_call(self, wav_bytes: bytes) -> bool:
        if not self.in_call or not wav_bytes:
            return False
        if self.playback_succeeds:
            self.playback_completed_count += 1
            return True
        return False

    def hangup_call(self) -> None:
        if self.in_call and self.playback_completed_count == 0 and self.playback_succeeds:
            self.hung_up_before_playback = True
        self.in_call = False
        self.hangup_count += 1
