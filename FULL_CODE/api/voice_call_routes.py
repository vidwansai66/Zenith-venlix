"""FastAPI router for provider-independent automated emergency voice calls."""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Form, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from api.voice_call_service import (
    EmergencyVoiceCallManager,
    MockTelephonyProvider,
    TwilioTelephonyProvider,
    VoiceScriptInput,
    get_village_wav_path,
    resolve_village_slug,
)

router = APIRouter(prefix="/v1/emergency-call", tags=["MedShield Emergency Voice Call"])


@lru_cache(maxsize=1)
def get_voice_call_manager() -> EmergencyVoiceCallManager:
    return EmergencyVoiceCallManager()


class EmergencyVoiceCallInitiateIn(BaseModel):
    request_id: str = Field(..., min_length=4, max_length=128)
    user_initiated: bool = Field(...)
    destination: str = Field(default="", max_length=32)
    patient_name: Optional[str] = Field(default=None, max_length=80)
    member_id: Optional[str] = Field(default=None, max_length=64)
    age_label: Optional[str] = Field(default=None, max_length=32)
    village: Optional[str] = Field(default=None, max_length=80)
    danger_sign: Optional[str] = Field(default=None, max_length=160)
    section_ids: List[str] = Field(default_factory=list, max_length=4)
    verified_details: Optional[str] = Field(default=None, max_length=160)
    asha_name: Optional[str] = Field(default=None, max_length=80)
    asha_id: Optional[str] = Field(default=None, max_length=64)
    asha_contact: Optional[str] = Field(default=None, max_length=32)
    language: str = Field(default="english", max_length=32)
    simulation_mode: bool = Field(default=False)


@router.get("/config")
def get_emergency_call_config() -> Dict[str, Any]:
    return get_voice_call_manager().get_config_summary()


@router.post("/initiate")
def initiate_emergency_voice_call(
    payload: EmergencyVoiceCallInitiateIn,
) -> Dict[str, Any]:
    mgr = get_voice_call_manager()
    if payload.simulation_mode:
        if not resolve_village_slug(payload.village):
            raise HTTPException(
                status_code=400,
                detail="Valid emergency village is required for Mode B simulation.",
            )
        if not isinstance(mgr.provider, MockTelephonyProvider):
            mgr.set_provider(MockTelephonyProvider(outcome="success", interactive=True))
    try:
        return mgr.initiate_call(
            request_id=payload.request_id,
            user_initiated=payload.user_initiated,
            destination=payload.destination,
            script_input=VoiceScriptInput(
                patient_name=payload.patient_name,
                member_id=payload.member_id,
                age_label=payload.age_label,
                village=payload.village,
                danger_sign=payload.danger_sign,
                section_ids=payload.section_ids,
                verified_details=payload.verified_details,
                asha_name=payload.asha_name,
                asha_id=payload.asha_id,
                asha_contact=payload.asha_contact,
                language=payload.language,
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/sim/latest")
def get_latest_simulated_call() -> Dict[str, Any]:
    record = get_voice_call_manager().get_latest_call()
    if not record:
        return {"active": False, "call": None}
    return {"active": True, "call": record.to_public_dict()}


@router.post("/sim/{call_id}/answer")
def answer_simulated_call_endpoint(call_id: str) -> Dict[str, Any]:
    try:
        record = get_voice_call_manager().answer_simulated_call(call_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not record:
        raise HTTPException(status_code=404, detail="Simulated call not found.")
    return record.to_public_dict()


@router.post("/sim/{call_id}/complete-playback")
def complete_simulated_playback_endpoint(call_id: str) -> Dict[str, Any]:
    try:
        record = get_voice_call_manager().complete_simulated_playback(call_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not record:
        raise HTTPException(status_code=404, detail="Simulated call not found.")
    return record.to_public_dict()


@router.post("/sim/{call_id}/fail")
def fail_simulated_call_endpoint(call_id: str, outcome: str = "rejected") -> Dict[str, Any]:
    record = get_voice_call_manager().fail_simulated_call(call_id, outcome=outcome)
    if not record:
        raise HTTPException(status_code=404, detail="Simulated call not found.")
    return record.to_public_dict()


@router.get("/audio/{village_slug}.wav")
def serve_village_wav(village_slug: str) -> FileResponse:
    wav = get_village_wav_path(village_slug)
    if not wav:
        raise HTTPException(status_code=404, detail=f"Prerecorded WAV not found for '{village_slug}'.")
    return FileResponse(path=str(wav), media_type="audio/wav", filename=wav.name)


@router.get("/{call_id}")
def get_emergency_voice_call_status(call_id: str) -> Dict[str, Any]:
    record = get_voice_call_manager().get_call(call_id)
    if not record:
        raise HTTPException(status_code=404, detail="Emergency call record not found.")
    return record.to_public_dict()


@router.post("/{call_id}/twiml")
@router.get("/{call_id}/twiml")
def get_emergency_call_twiml(call_id: str) -> Response:
    mgr = get_voice_call_manager()
    record = mgr.get_call(call_id)
    if not record:
        raise HTTPException(status_code=404, detail="Emergency call record not found.")
    twiml = TwilioTelephonyProvider().build_twiml(record)
    return Response(content=twiml, media_type="application/xml")


@router.post("/{call_id}/webhook/status")
def handle_emergency_call_status_webhook(
    call_id: str,
    CallStatus: str = Form(default=""),
) -> Dict[str, Any]:
    record = get_voice_call_manager().handle_provider_status_callback(call_id, CallStatus)
    if not record:
        raise HTTPException(status_code=404, detail="Emergency call record not found.")
    return {"ok": True, "call_id": call_id, "status": record.status}
