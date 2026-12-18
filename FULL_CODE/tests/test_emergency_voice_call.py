"""Automated tests for provider-independent MedShield Emergency Voice Call service."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.data_app import create_app
from api.voice_call_routes import get_voice_call_manager
from api.voice_call_service import (
    EmergencyVoiceCallManager,
    MockTelephonyProvider,
    UnconfiguredTelephonyProvider,
    VoiceScriptInput,
    build_emergency_voice_script,
)


def test_voice_script_generation_and_missing_fields():
    full = build_emergency_voice_script(
        VoiceScriptInput(
            patient_name="Sita Devi",
            age_label="26 yrs",
            village="Belwadi Tola",
            section_ids=["ESC-2.1"],
            verified_details="BP 160/100",
            asha_contact="9876543210",
            language="english",
        )
    )
    assert full["supported"] is True
    assert full["tts_locale"] == "en-IN"
    assert "Sita Devi" in full["script"]
    assert "26 yrs" in full["script"]
    assert "Belwadi Tola" in full["script"]
    assert "bleeding during pregnancy (ESC-2.1)" in full["script"]
    assert "BP 160/100" in full["script"]
    assert "9876543210" in full["script"]

    minimal = build_emergency_voice_script(VoiceScriptInput(section_ids=["ESC-4.3"], language="english"))
    assert minimal["supported"] is True
    assert "newborn hypothermia or cold baby (ESC-4.3)" in minimal["script"]
    assert "aged" not in minimal["script"]
    assert ", from " not in minimal["script"]
    assert "None" not in minimal["script"]


@pytest.mark.parametrize(
    "lang,expected_locale,expected_phrase",
    [
        ("telugu_script", "te-IN", "మెడ్ షీల్డ్ నుండి అత్యవసర హెచ్చరిక"),
        ("tenglish", "te-IN", "MedShield nundi emergency alert"),
        ("hindi_script", "hi-IN", "मेडशील्ड से आपातकालीन सूचना"),
        ("hinglish", "hi-IN", "MedShield se emergency alert"),
        ("marathi_script", "mr-IN", "मेडशील्ड कडून आपत्कालीन सूचना"),
        ("bengali_script", "bn-IN", "মেডশিল্ড থেকে জরুরি সতর্কতা"),
        ("english", "en-IN", "Emergency alert from MedShield"),
    ],
)
def test_voice_script_all_supported_languages(lang, expected_locale, expected_phrase):
    res = build_emergency_voice_script(
        VoiceScriptInput(
            patient_name="Rani",
            village="Amrapur",
            section_ids=["ESC-2.2"],
            language=lang,
        )
    )
    assert res["supported"] is True
    assert res["tts_locale"] == expected_locale
    assert expected_phrase in res["script"]
    assert "Amrapur" in res["script"]


def test_unsupported_language_does_not_silently_fallback_to_english():
    res = build_emergency_voice_script(
        VoiceScriptInput(village="Amrapur", section_ids=["ESC-2.1"], language="tamil_script")
    )
    assert res["supported"] is False
    assert res["script"] == ""
    assert "not supported" in res["unsupported_reason"]


def test_mock_provider_full_lifecycle_and_hangup_after_playback(monkeypatch):
    monkeypatch.setenv("MEDSHIELD_HOSPITAL_PHONE", "0000000000")
    mock_prov = MockTelephonyProvider(outcome="success")
    mgr = EmergencyVoiceCallManager(provider=mock_prov)

    res = mgr.initiate_call(
        request_id="req-101",
        user_initiated=True,
        script_input=VoiceScriptInput(
            patient_name="Lakshmi",
            age_label="24 yrs",
            village="Kesarganj",
            section_ids=["ESC-2.7"],
            language="english",
        ),
    )
    assert res["status"] == "disconnected"
    assert res["playback_confirmed"] is True
    assert res["auto_disconnected"] is True
    assert res["duplicate_prevented"] is False
    assert mock_prov.calls_started == 1

    stages = [ev.split(":")[-1] for ev in res["events"]]
    assert stages == [
        "initiated",
        "ringing",
        "answered",
        "playing_message",
        "playback_completed",
        "disconnected",
    ]

    # Duplicate request_id is idempotent and does NOT place another call
    dup = mgr.initiate_call(
        request_id="req-101",
        user_initiated=True,
        script_input=VoiceScriptInput(village="Kesarganj", section_ids=["ESC-2.7"]),
    )
    assert dup["call_id"] == res["call_id"]
    assert dup["duplicate_prevented"] is True
    assert mock_prov.calls_started == 1


@pytest.mark.parametrize(
    "outcome",
    ["busy", "no_answer", "rejected", "network_failure", "provider_failure"],
)
def test_mock_provider_failure_outcomes_never_claim_playback_delivered(monkeypatch, outcome):
    monkeypatch.setenv("MEDSHIELD_HOSPITAL_PHONE", "0000000000")
    mgr = EmergencyVoiceCallManager(provider=MockTelephonyProvider(outcome=outcome))
    res = mgr.initiate_call(
        request_id=f"req-{outcome}",
        user_initiated=True,
        script_input=VoiceScriptInput(village="Dhanpura", section_ids=["ESC-1.2"]),
    )
    assert res["status"] == outcome
    assert res["playback_confirmed"] is False
    assert res["auto_disconnected"] is False


def test_auto_call_rejected_without_explicit_user_tap():
    mgr = EmergencyVoiceCallManager(provider=MockTelephonyProvider())
    with pytest.raises(ValueError, match="user_initiated=True"):
        mgr.initiate_call(
            request_id="req-auto",
            user_initiated=False,
            script_input=VoiceScriptInput(village="Dhanpura", section_ids=["ESC-1.2"]),
        )


def test_unconfigured_provider_reports_missing_credentials_honestly(monkeypatch):
    monkeypatch.setenv("MEDSHIELD_HOSPITAL_PHONE", "0000000000")
    mgr = EmergencyVoiceCallManager(provider=UnconfiguredTelephonyProvider())
    res = mgr.initiate_call(
        request_id="req-unconf",
        user_initiated=True,
        script_input=VoiceScriptInput(village="Sitapahari", section_ids=["ESC-5.2"]),
    )
    assert res["status"] == "provider_unconfigured"
    assert res["playback_confirmed"] is False
    assert res["auto_disconnected"] is False
    cfg = mgr.get_config_summary()
    assert cfg["configured"] is False
    assert len(cfg["missing_env_vars"]) >= 1


def test_empty_hospital_phone_does_not_dial(monkeypatch):
    monkeypatch.delenv("MEDSHIELD_HOSPITAL_PHONE", raising=False)
    mock_prov = MockTelephonyProvider(outcome="success")
    mgr = EmergencyVoiceCallManager(provider=mock_prov)
    cfg = mgr.get_config_summary()
    assert cfg["hospital_phone_configured"] is False
    assert cfg["sample_hospital_number"] == ""
    with pytest.raises(ValueError, match="Set the hospital number in Settings"):
        mgr.initiate_call(
            request_id="req-missing-phone",
            user_initiated=True,
            script_input=VoiceScriptInput(village="Sitapahari", section_ids=["ESC-5.2"]),
        )
    assert mock_prov.calls_started == 0


def test_fastapi_routes_and_twiml_hangup_after_say(monkeypatch):
    monkeypatch.setenv("MEDSHIELD_HOSPITAL_PHONE", "0000000000")
    app = create_app()
    mgr = get_voice_call_manager()
    orig = mgr.provider
    try:
        mgr.set_provider(MockTelephonyProvider(outcome="success"))
        client = TestClient(app)

        cfg = client.get("/v1/emergency-call/config")
        assert cfg.status_code == 200
        assert cfg.json()["sample_hospital_number"] == "0000000000"
        assert cfg.json()["hospital_phone_configured"] is True

        init_resp = client.post(
            "/v1/emergency-call/initiate",
            json={
                "request_id": "api-req-1",
                "user_initiated": True,
                "patient_name": "Meena",
                "village": "Navagaon Khurd",
                "section_ids": ["ESC-2.1"],
                "language": "hinglish",
            },
        )
        assert init_resp.status_code == 200
        data = init_resp.json()
        assert data["status"] == "disconnected"
        assert data["playback_confirmed"] is True

        twiml_resp = client.get(f"/v1/emergency-call/{data['call_id']}/twiml")
        assert twiml_resp.status_code == 200
        assert '<Say language="hi-IN">' in twiml_resp.text
        assert twiml_resp.text.index("<Say") < twiml_resp.text.index("<Hangup/>")

        bad_resp = client.post(
            "/v1/emergency-call/initiate",
            json={
                "request_id": "api-req-bad",
                "user_initiated": False,
                "section_ids": ["ESC-2.1"],
            },
        )
        assert bad_resp.status_code == 400
    finally:
        mgr.set_provider(orig)


def test_six_prerecorded_village_wavs_and_interactive_simulation_lifecycle(monkeypatch):
    monkeypatch.setenv("MEDSHIELD_HOSPITAL_PHONE", "0000000000")
    from api.voice_call_service import get_village_wav_path, resolve_village_slug

    villages = [
        "Amrapur",
        "Belwadi Tola",
        "Kesarganj",
        "Dhanpura",
        "Navagaon Khurd",
        "Sitapahari",
    ]
    for v in villages:
        slug = resolve_village_slug(v)
        assert slug is not None
        wav = get_village_wav_path(slug)
        assert wav is not None and wav.is_file()
        assert wav.stat().st_size > 10000

    app = create_app()
    mgr = get_voice_call_manager()
    orig = mgr.provider
    try:
        mgr.set_provider(MockTelephonyProvider(outcome="success", interactive=True))
        client = TestClient(app)

        # Missing/ambiguous village rejected in simulation_mode
        missing_v = client.post(
            "/v1/emergency-call/initiate",
            json={
                "request_id": "sim-bad-village",
                "user_initiated": True,
                "simulation_mode": True,
                "section_ids": ["ESC-2.1"],
            },
        )
        assert missing_v.status_code == 400

        # Initiate valid Mode B simulation call
        init_r = client.post(
            "/v1/emergency-call/initiate",
            json={
                "request_id": "sim-req-1",
                "user_initiated": True,
                "simulation_mode": True,
                "village": "Sitapahari",
                "section_ids": ["ESC-2.1"],
                "language": "english",
            },
        )
        assert init_r.status_code == 200
        call = init_r.json()
        cid = call["call_id"]
        assert call["status"] == "ringing"
        assert call["is_simulation"] is True
        assert call["audio_url"] == "/v1/emergency-call/audio/sitapahari.wav"
        assert call["playback_confirmed"] is False

        # Cannot complete playback before receiver answers
        premature = client.post(f"/v1/emergency-call/sim/{cid}/complete-playback")
        assert premature.status_code == 400

        # Receiver answers -> answered -> playing_message
        ans = client.post(f"/v1/emergency-call/sim/{cid}/answer")
        assert ans.status_code == 200
        assert ans.json()["status"] == "playing_message"

        # Audio file serves cleanly
        wav_resp = client.get(call["audio_url"])
        assert wav_resp.status_code == 200
        assert wav_resp.headers["content-type"] == "audio/wav"

        # Receiver confirms playback ended -> playback_completed -> disconnected
        done = client.post(f"/v1/emergency-call/sim/{cid}/complete-playback")
        assert done.status_code == 200
        done_data = done.json()
        assert done_data["status"] == "disconnected"
        assert done_data["playback_confirmed"] is True
        assert done_data["auto_disconnected"] is True

        # Latest endpoint returns the call
        latest = client.get("/v1/emergency-call/sim/latest")
        assert latest.status_code == 200
        assert latest.json()["call"]["call_id"] == cid

        # Rejection/busy test
        init_rej = client.post(
            "/v1/emergency-call/initiate",
            json={
                "request_id": "sim-req-rej",
                "user_initiated": True,
                "simulation_mode": True,
                "village": "Amrapur",
                "section_ids": ["ESC-1.1"],
            },
        )
        rej_cid = init_rej.json()["call_id"]
        rej = client.post(f"/v1/emergency-call/sim/{rej_cid}/fail?outcome=busy")
        assert rej.status_code == 200
        assert rej.json()["status"] == "busy"
        assert rej.json()["playback_confirmed"] is False
    finally:
        mgr.set_provider(orig)
