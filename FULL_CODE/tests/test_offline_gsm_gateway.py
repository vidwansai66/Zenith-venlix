"""Mock tests for hardware-independent Portable Offline GSM Gateway."""

from __future__ import annotations

import pytest

from gateway.hardware import SimulatedGsmGatewayHardware, SimulatedTtsEngine
from gateway.protocol import (
    EmergencyGatewayPayload,
    decrypt_ble_frame,
    encrypt_ble_frame,
)
from gateway.service import OfflineGsmGatewayService


def test_encrypted_ble_frame_roundtrip_and_identity_check():
    key = b"medshield-dev-ble-key-32bytes!!!"
    payload = EmergencyGatewayPayload(
        request_id="gw-req-1",
        hospital_number="0000000000",
        danger_sign="bleeding during pregnancy (ESC-2.1)",
        language="english",
        voice_script="Emergency alert from MedShield. Patient Sita, from Belwadi Tola.",
        asha_id="ASHA-RRR5",
        patient_name="Sita",
        village="Belwadi Tola",
    )
    frame = encrypt_ble_frame(payload.to_dict(), key, "medshield-gw-sim-01")
    assert frame["gateway_id"] == "medshield-gw-sim-01"
    assert "Sita" not in frame["ciphertext"]

    decoded = decrypt_ble_frame(frame, key, "medshield-gw-sim-01")
    assert decoded["hospital_number"] == "0000000000"
    assert decoded["village"] == "Belwadi Tola"

    with pytest.raises(ValueError, match="Gateway identity mismatch"):
        decrypt_ble_frame(frame, key, "wrong-gw-id")


def test_simulated_gateway_full_call_lifecycle_and_hangup_after_playback():
    hw = SimulatedGsmGatewayHardware(gateway_id="medshield-gw-sim-01")
    svc = OfflineGsmGatewayService(hardware=hw, tts=SimulatedTtsEngine(), gateway_id="medshield-gw-sim-01")

    payload = EmergencyGatewayPayload(
        request_id="gw-req-2",
        hospital_number="0000000000",
        danger_sign="pregnancy convulsions (ESC-2.2)",
        language="telugu_script",
        voice_script="మెడ్ షీల్డ్ నుండి అత్యవసర హెచ్చరిక.",
        asha_id="ASHA-RRR5",
        village="Amrapur",
    )
    frame = encrypt_ble_frame(payload.to_dict(), svc.shared_ble_key, svc.gateway_id)
    res = svc.handle_encrypted_ble_frame(frame)

    assert res["ack_sent"] is True
    assert res["status"] == "disconnected"
    assert res["playback_confirmed"] is True
    assert res["auto_disconnected"] is True
    assert res["duplicate_prevented"] is False
    assert hw.calls_dialed == 1
    assert hw.playback_completed_count == 1
    assert hw.hangup_count == 1
    assert hw.hung_up_before_playback is False
    assert res["events"] == [
        "received",
        "dialing",
        "answered",
        "playing_message",
        "playback_completed",
        "disconnected",
    ]

    # Duplicate request_id is blocked without dialing again
    dup = svc.handle_encrypted_ble_frame(frame)
    assert dup["duplicate_prevented"] is True
    assert hw.calls_dialed == 1


def test_gateway_handles_missing_sim_network_busy_and_ble_disconnect_reconnect():
    no_sim_hw = SimulatedGsmGatewayHardware(sim_ready=False)
    svc_no_sim = OfflineGsmGatewayService(hardware=no_sim_hw)
    r_sim = svc_no_sim.process_emergency_call(
        EmergencyGatewayPayload(
            request_id="gw-nosim",
            hospital_number="0000000000",
            danger_sign="ESC-1.1",
            language="english",
            voice_script="Emergency alert.",
            asha_id="ASHA-1",
        )
    )
    assert r_sim["status"] == "no_sim"
    assert r_sim["playback_confirmed"] is False

    no_net_hw = SimulatedGsmGatewayHardware(network_registered=False)
    svc_no_net = OfflineGsmGatewayService(hardware=no_net_hw)
    r_net = svc_no_net.process_emergency_call(
        EmergencyGatewayPayload(
            request_id="gw-nonet",
            hospital_number="0000000000",
            danger_sign="ESC-1.1",
            language="english",
            voice_script="Emergency alert.",
            asha_id="ASHA-1",
        )
    )
    assert r_net["status"] == "no_network"
    assert r_net["playback_confirmed"] is False

    busy_hw = SimulatedGsmGatewayHardware(dial_outcome="busy")
    svc_busy = OfflineGsmGatewayService(hardware=busy_hw)
    r_busy = svc_busy.process_emergency_call(
        EmergencyGatewayPayload(
            request_id="gw-busy",
            hospital_number="0000000000",
            danger_sign="ESC-1.1",
            language="english",
            voice_script="Emergency alert.",
            asha_id="ASHA-1",
        )
    )
    assert r_busy["status"] == "busy"
    assert r_busy["playback_confirmed"] is False

    # Connection loss & reconnection
    svc_conn = OfflineGsmGatewayService(hardware=SimulatedGsmGatewayHardware())
    svc_conn.ble_connected = False
    frame = encrypt_ble_frame(
        EmergencyGatewayPayload(
            request_id="gw-reconn",
            hospital_number="0000000000",
            danger_sign="ESC-2.1",
            language="english",
            voice_script="Emergency alert.",
            asha_id="ASHA-1",
        ).to_dict(),
        svc_conn.shared_ble_key,
        svc_conn.gateway_id,
    )
    with pytest.raises(ConnectionError):
        svc_conn.handle_encrypted_ble_frame(frame)

    svc_conn.ble_connected = True
    r_ok = svc_conn.handle_encrypted_ble_frame(frame)
    assert r_ok["status"] == "disconnected"
    assert r_ok["playback_confirmed"] is True
