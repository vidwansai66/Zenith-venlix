"""Provider-independent Automated Emergency Voice Call service for MedShield.

Architecture:
    Emergency UI tap (user_initiated=True)
    -> FastAPI /v1/emergency-call/initiate
    -> EmergencyVoiceCallManager (idempotency + lifecycle state machine)
    -> TelephonyProvider (Mock / Twilio / Exotel / Unconfigured)
    -> Hospital answers -> Play localized voice script -> Confirm playback -> Hangup
"""

from __future__ import annotations

import os
import re
import threading
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape as xml_escape

VILLAGE_AUDIO_DIR = Path(__file__).resolve().parent / "audio" / "villages"
VILLAGE_SLUGS: Dict[str, str] = {
    "amrapur": "Amrapur",
    "belwadi tola": "Belwadi Tola",
    "belwadi_tola": "Belwadi Tola",
    "kesarganj": "Kesarganj",
    "dhanpura": "Dhanpura",
    "navagaon khurd": "Navagaon Khurd",
    "navagaon_khurd": "Navagaon Khurd",
    "sitapahari": "Sitapahari",
}


def resolve_village_slug(raw: Optional[str]) -> Optional[str]:
    clean = re.sub(r"\s+", " ", (raw or "").strip().lower())
    if not clean:
        return None
    canonical = VILLAGE_SLUGS.get(clean)
    if not canonical:
        return None
    return canonical.lower().replace(" ", "_")


def get_village_wav_path(slug: str) -> Optional[Path]:
    clean_slug = re.sub(r"[^a-z_]", "", (slug or "").lower())
    if not clean_slug:
        return None
    candidate = VILLAGE_AUDIO_DIR / f"{clean_slug}.wav"
    return candidate if candidate.is_file() else None


DEFAULT_HOSPITAL_PHONE = ""
SAMPLE_HOSPITAL_PHONE = DEFAULT_HOSPITAL_PHONE
SAMPLE_HOSPITAL_LABEL = "Chandrapuri District Hospital"


def get_configured_hospital_phone() -> str:
    """Return configured hospital phone number from MEDSHIELD_HOSPITAL_PHONE (empty if unset)."""
    return _normalize_phone(os.getenv("MEDSHIELD_HOSPITAL_PHONE", ""))


TERMINAL_STATES = {
    "disconnected",
    "busy",
    "no_answer",
    "rejected",
    "network_failure",
    "provider_failure",
    "provider_unconfigured",
}

ACTIVE_STATES = {
    "initiated",
    "ringing",
    "answered",
    "playing_message",
    "playback_completed",
}

SUPPORTED_VOICE_LANGUAGES: Dict[str, Dict[str, str]] = {
    "english": {"tts_locale": "en-IN", "label": "English (India)"},
    "hinglish": {"tts_locale": "hi-IN", "label": "Hinglish / Hindi (India)"},
    "hindi_script": {"tts_locale": "hi-IN", "label": "Hindi (India)"},
    "telugu_script": {"tts_locale": "te-IN", "label": "Telugu (India)"},
    "tenglish": {"tts_locale": "te-IN", "label": "Tenglish / Telugu (India)"},
    "marathi_script": {"tts_locale": "mr-IN", "label": "Marathi (India)"},
    "bengali_script": {"tts_locale": "bn-IN", "label": "Bengali (India)"},
}

ESC_VOICE_LABELS: Dict[str, str] = {
    "ESC-1.1": "immediate emergency referral required",
    "ESC-1.2": "severe bleeding or shock sign",
    "ESC-1.3": "convulsions or unconsciousness",
    "ESC-1.4": "severe headache, blurred vision, or high blood pressure",
    "ESC-2.1": "bleeding during pregnancy",
    "ESC-2.2": "pregnancy convulsions or eclampsia sign",
    "ESC-2.3": "high blood pressure in pregnancy",
    "ESC-2.4": "reduced foetal movement or early leaking",
    "ESC-2.5": "breathing difficulty or severe anaemia in pregnancy",
    "ESC-2.6": "prolonged labour or placenta danger sign",
    "ESC-2.7": "heavy bleeding after delivery",
    "ESC-3.1": "obstetric emergency referral",
    "ESC-3.4": "fast breathing or chest indrawing",
    "ESC-4.1": "newborn danger sign",
    "ESC-4.2": "newborn poor feeding or lethargy",
    "ESC-4.3": "newborn hypothermia or cold baby",
    "ESC-5.1": "child convulsions or lethargy",
    "ESC-5.2": "child fast breathing or pneumonia danger",
    "ESC-5.3": "child severe dehydration or persistent vomiting",
    "ESC-6.1": "adult severe hypertension or chest pain",
    "ESC-6.2": "adult severe low or high blood sugar danger",
}


def _clean_text(value: Optional[str], max_len: int = 80) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value.replace("\r", " ").replace("\n", " ")).strip()[:max_len].strip()


def _normalize_phone(raw: Optional[str]) -> str:
    return re.sub(r"[^\d+]", "", raw or "").strip()


def _mask_phone(phone: str) -> str:
    if len(phone) <= 4:
        return "****"
    return f"***{phone[-4:]}"


def normalize_voice_language(raw: Optional[str]) -> tuple[str, bool, Optional[str]]:
    v = (raw or "english").strip().lower()
    aliases = {
        "en": "english",
        "en-in": "english",
        "english": "english",
        "hi": "hindi_script",
        "hi-in": "hindi_script",
        "hindi": "hindi_script",
        "hindi_script": "hindi_script",
        "hinglish": "hinglish",
        "te": "telugu_script",
        "te-in": "telugu_script",
        "telugu": "telugu_script",
        "telugu_script": "telugu_script",
        "tenglish": "tenglish",
        "mr": "marathi_script",
        "mr-in": "marathi_script",
        "marathi": "marathi_script",
        "marathi_script": "marathi_script",
        "bn": "bengali_script",
        "bn-in": "bengali_script",
        "bengali": "bengali_script",
        "bengali_script": "bengali_script",
    }
    norm = aliases.get(v)
    if norm and norm in SUPPORTED_VOICE_LANGUAGES:
        return norm, True, None
    return (
        v,
        False,
        f"Requested voice language '{raw}' is not supported without falling back to English.",
    )


@dataclass
class VoiceScriptInput:
    patient_name: Optional[str] = None
    member_id: Optional[str] = None
    age_label: Optional[str] = None
    village: Optional[str] = None
    danger_sign: Optional[str] = None
    section_ids: List[str] = field(default_factory=list)
    verified_details: Optional[str] = None
    asha_name: Optional[str] = None
    asha_id: Optional[str] = None
    asha_contact: Optional[str] = None
    language: str = "english"


def resolve_voice_danger_sign(explicit: Optional[str], section_ids: List[str]) -> str:
    clean = _clean_text(explicit, 100)
    if clean:
        return clean
    for raw_id in section_ids:
        sec_id = (raw_id or "").strip().upper()
        if sec_id in ESC_VOICE_LABELS:
            return f"{ESC_VOICE_LABELS[sec_id]} ({sec_id})"
    first = next((s.strip() for s in section_ids if s and s.strip()), "")
    if first:
        return f"emergency danger sign ({first})"
    return "emergency danger sign detected"


def build_emergency_voice_script(inp: VoiceScriptInput) -> Dict[str, Any]:
    lang, supported, unsupported_reason = normalize_voice_language(inp.language)
    if not supported:
        return {
            "language": lang,
            "supported": False,
            "tts_locale": None,
            "script": "",
            "unsupported_reason": unsupported_reason,
        }

    name = _clean_text(inp.patient_name, 40)
    member_id = _clean_text(inp.member_id, 20)
    age = _clean_text(inp.age_label, 20)
    village = _clean_text(inp.village, 40)
    danger = resolve_voice_danger_sign(inp.danger_sign, inp.section_ids)
    details = _clean_text(inp.verified_details, 80)
    asha_id = _clean_text(inp.asha_id, 20)
    asha_contact = _clean_text(inp.asha_contact, 20)

    tts_locale = SUPPORTED_VOICE_LANGUAGES[lang]["tts_locale"]

    if lang == "telugu_script":
        patient_part = name or (f"సభ్యుని ఐడి {member_id}" if member_id else "రోగి")
        age_part = f", వయసు {age}" if age else ""
        village_part = f", గ్రామం {village}" if village else ""
        details_part = f" ధృవీకరించిన వివరాలు: {details}." if details else ""
        asha_part = f" ఆశా సంప్రదింపు: {asha_contact or asha_id}." if (asha_contact or asha_id) else ""
        script = (
            f"మెడ్ షీల్డ్ నుండి అత్యవసర హెచ్చరిక. {patient_part}{age_part}{village_part}. "
            f"గుర్తించిన ప్రమాద లక్షణం: {danger}.{details_part} "
            f"దయచేసి తక్షణ వైద్య పరీక్షకు ఏర్పాట్లు చేయండి.{asha_part} "
            f"ఇది ఆశా కార్యకర్త నుండి స్వయంచాలక అత్యవసర సమాచారం."
        )
    elif lang == "tenglish":
        patient_part = name or (f"member ID {member_id}" if member_id else "Patient")
        age_part = f", age {age}" if age else ""
        village_part = f", village {village}" if village else ""
        details_part = f" Verified readings: {details}." if details else ""
        asha_part = f" ASHA contact: {asha_contact or asha_id}." if (asha_contact or asha_id) else ""
        script = (
            f"MedShield nundi emergency alert. {patient_part}{age_part}{village_part}. "
            f"Gurtinchina danger sign: {danger}.{details_part} "
            f"Dayachesi ventane medical assessment erpatu cheyandi.{asha_part} "
            f"Idi ASHA worker nundi automated emergency notification."
        )
    elif lang == "hindi_script":
        patient_part = name or (f"सदस्य आईडी {member_id}" if member_id else "रोगी")
        age_part = f", उम्र {age}" if age else ""
        village_part = f", ग्राम {village}" if village else ""
        details_part = f" प्रमाणित विवरण: {details}।" if details else ""
        asha_part = f" आशा संपर्क: {asha_contact or asha_id}।" if (asha_contact or asha_id) else ""
        script = (
            f"मेडशील्ड से आपातकालीन सूचना। {patient_part}{age_part}{village_part}। "
            f"पाया गया खतरे का लक्षण: {danger}।{details_part} "
            f"कृपया तुरंत चिकित्सकीय जांच की व्यवस्था करें।{asha_part} "
            f"यह आशा कार्यकर्ता की ओर से स्वचालित आपातकालीन सूचना है।"
        )
    elif lang == "hinglish":
        patient_part = name or (f"member ID {member_id}" if member_id else "Mareez")
        age_part = f", umr {age}" if age else ""
        village_part = f", gaon {village}" if village else ""
        details_part = f" Verified readings: {details}." if details else ""
        asha_part = f" ASHA contact: {asha_contact or asha_id}." if (asha_contact or asha_id) else ""
        script = (
            f"MedShield se emergency alert. {patient_part}{age_part}{village_part}. "
            f"Paya gaya khatre ka lakshan: {danger}.{details_part} "
            f"Kripya turant medical jaanch ki vyavastha karein.{asha_part} "
            f"Yeh ASHA worker ki taraf se automated emergency notification hai."
        )
    elif lang == "marathi_script":
        patient_part = name or (f"सदस्य आयडी {member_id}" if member_id else "रुग्ण")
        age_part = f", वय {age}" if age else ""
        village_part = f", गाव {village}" if village else ""
        details_part = f" प्रमाणित तपशील: {details}." if details else ""
        asha_part = f" आशा संपर्क: {asha_contact or asha_id}." if (asha_contact or asha_id) else ""
        script = (
            f"मेडशील्ड कडून आपत्कालीन सूचना. {patient_part}{age_part}{village_part}. "
            f"आढळलेले धोक्याचे लक्षण: {danger}.{details_part} "
            f"कृपया तात्काळ वैद्यकीय तपासणीची व्यवस्था करा.{asha_part} "
            f"ही आशा कार्यकर्तीकडून स्वयंचलित आपत्कालीन सूचना आहे."
        )
    elif lang == "bengali_script":
        patient_part = name or (f"সদস্য আইডি {member_id}" if member_id else "রোগী")
        age_part = f", বয়স {age}" if age else ""
        village_part = f", গ্রাম {village}" if village else ""
        details_part = f" যাচাইকৃত তথ্য: {details}।" if details else ""
        asha_part = f" আশা যোগাযোগ: {asha_contact or asha_id}।" if (asha_contact or asha_id) else ""
        script = (
            f"মেডশিল্ড থেকে জরুরি সতর্কতা। {patient_part}{age_part}{village_part}। "
            f"শনাক্ত বিপদচিহ্ন: {danger}।{details_part} "
            f"অনুগ্রহ করে দ্রুত চিকিৎসার ব্যবস্থা করুন।{asha_part} "
            f"এটি আশা কর্মীর পক্ষ থেকে স্বয়ংক্রিয় জরুরি বার্তা।"
        )
    else:
        patient_part = f"Patient {name}" if name else (f"Patient ID {member_id}" if member_id else "Patient")
        age_part = f", aged {age}" if age else ""
        village_part = f", from {village}" if village else ""
        details_part = f" {details}." if details else ""
        asha_part = f" ASHA callback: {asha_contact or asha_id}." if (asha_contact or asha_id) else ""
        script = (
            f"Emergency alert from MedShield. {patient_part}{age_part}{village_part}. "
            f"The identified danger sign is {danger}.{details_part} "
            f"Please arrange urgent medical assessment.{asha_part} "
            f"This is an automated emergency notification from the ASHA worker."
        )

    return {
        "language": lang,
        "supported": True,
        "tts_locale": tts_locale,
        "script": script.strip(),
        "unsupported_reason": None,
    }


@dataclass
class CallRecord:
    call_id: str
    request_id: str
    destination: str
    provider: str
    language: str
    tts_locale: str
    voice_script: str
    status: str = "initiated"
    playback_confirmed: bool = False
    auto_disconnected: bool = False
    error_message: Optional[str] = None
    provider_call_sid: Optional[str] = None
    village: Optional[str] = None
    village_slug: Optional[str] = None
    audio_url: Optional[str] = None
    is_simulation: bool = False
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    events: List[str] = field(default_factory=list)

    def transition(self, next_status: str, note: Optional[str] = None) -> None:
        self.status = next_status
        self.updated_at = datetime.now(timezone.utc).isoformat()
        if next_status == "playback_completed":
            self.playback_confirmed = True
        if next_status == "disconnected" and self.playback_confirmed:
            self.auto_disconnected = True
        if note:
            self.error_message = note
        self.events.append(f"{self.updated_at}:{next_status}")

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "call_id": self.call_id,
            "request_id": self.request_id,
            "destination": self.destination,
            "is_sample_number": bool(
                get_configured_hospital_phone() and self.destination == get_configured_hospital_phone()
            ),
            "provider": self.provider,
            "language": self.language,
            "tts_locale": self.tts_locale,
            "voice_script": self.voice_script,
            "status": self.status,
            "playback_confirmed": self.playback_confirmed,
            "auto_disconnected": self.auto_disconnected,
            "error_message": self.error_message,
            "village": self.village,
            "village_slug": self.village_slug,
            "audio_url": self.audio_url,
            "is_simulation": self.is_simulation,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "events": list(self.events),
        }


class TelephonyProvider(ABC):
    name: str = "base"

    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    def missing_config_keys(self) -> List[str]: ...

    @abstractmethod
    def start_outbound_call(self, record: CallRecord, manager: "EmergencyVoiceCallManager") -> CallRecord: ...


class UnconfiguredTelephonyProvider(TelephonyProvider):
    name = "unconfigured"

    def is_configured(self) -> bool:
        return False

    def missing_config_keys(self) -> List[str]:
        return [
            "MEDSHIELD_TELEPHONY_PROVIDER (e.g., twilio or exotel)",
            "TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN / TWILIO_FROM_NUMBER",
            "MEDSHIELD_PUBLIC_BASE_URL (HTTPS webhook base for TwiML Say + Hangup)",
        ]

    def start_outbound_call(self, record: CallRecord, manager: "EmergencyVoiceCallManager") -> CallRecord:
        record.transition(
            "provider_unconfigured",
            "No telephony gateway credentials are configured on the backend. "
            "Configure Twilio/Exotel env vars to place live automated voice calls.",
        )
        return record


class MockTelephonyProvider(TelephonyProvider):
    """Deterministic mock telephony provider for automated tests & controlled simulation."""

    name = "mock"

    def __init__(self, outcome: str = "success", interactive: bool = False):
        self.outcome = outcome
        self.interactive = interactive
        self.calls_started: int = 0

    def is_configured(self) -> bool:
        return True

    def missing_config_keys(self) -> List[str]:
        return []

    def start_outbound_call(self, record: CallRecord, _manager: "EmergencyVoiceCallManager") -> CallRecord:
        self.calls_started += 1
        record.is_simulation = True
        record.provider_call_sid = f"MOCK-{uuid.uuid4().hex[:10]}"
        record.transition("ringing")

        if self.outcome in {
            "busy",
            "no_answer",
            "rejected",
            "network_failure",
            "provider_failure",
        }:
            record.transition(self.outcome, f"Simulated telephony outcome: {self.outcome}")
            return record

        if self.interactive:
            # Wait in 'ringing' until the simulated hospital receiver explicitly answers.
            return record

        record.transition("answered")
        record.transition("playing_message")
        record.transition("playback_completed")
        record.transition("disconnected")
        return record


class TwilioTelephonyProvider(TelephonyProvider):
    """Twilio Programmable Voice adapter using backend environment credentials only."""

    name = "twilio"

    def __init__(self) -> None:
        self.account_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        self.auth_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        self.from_number = os.getenv("TWILIO_FROM_NUMBER", "").strip()
        self.public_base_url = os.getenv("MEDSHIELD_PUBLIC_BASE_URL", "").strip().rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.account_sid and self.auth_token and self.from_number and self.public_base_url)

    def missing_config_keys(self) -> List[str]:
        missing: List[str] = []
        if not self.account_sid:
            missing.append("TWILIO_ACCOUNT_SID")
        if not self.auth_token:
            missing.append("TWILIO_AUTH_TOKEN")
        if not self.from_number:
            missing.append("TWILIO_FROM_NUMBER")
        if not self.public_base_url:
            missing.append("MEDSHIELD_PUBLIC_BASE_URL")
        return missing

    def build_twiml(self, record: CallRecord) -> str:
        safe_script = xml_escape(record.voice_script)
        safe_locale = xml_escape(record.tts_locale or "en-IN")
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            f'<Say language="{safe_locale}">{safe_script}</Say>'
            "<Hangup/>"
            "</Response>"
        )

    def start_outbound_call(self, record: CallRecord, _manager: "EmergencyVoiceCallManager") -> CallRecord:
        if not self.is_configured():
            record.transition(
                "provider_unconfigured",
                "Missing Twilio configuration: " + ", ".join(self.missing_config_keys()),
            )
            return record

        import base64
        import json
        import urllib.error
        import urllib.parse
        import urllib.request

        to_e164 = record.destination if record.destination.startswith("+") else f"+91{record.destination}"
        twiml_url = f"{self.public_base_url}/v1/emergency-call/{record.call_id}/twiml"
        status_url = f"{self.public_base_url}/v1/emergency-call/{record.call_id}/webhook/status"

        form = urllib.parse.urlencode(
            {
                "To": to_e164,
                "From": self.from_number,
                "Url": twiml_url,
                "StatusCallback": status_url,
                "StatusCallbackEvent": "initiated ringing answered completed",
                "Timeout": "30",
            }
        ).encode("utf-8")

        token = base64.b64encode(f"{self.account_sid}:{self.auth_token}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Calls.json",
            data=form,
            method="POST",
            headers={
                "Authorization": f"Basic {token}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            record.provider_call_sid = data.get("sid")
            record.transition("ringing")
            return record
        except urllib.error.URLError as exc:
            record.transition("network_failure", f"Telephony network error: {exc}")
            return record
        except Exception as exc:
            record.transition("provider_failure", f"Telephony provider error: {exc}")
            return record


def resolve_telephony_provider_from_env() -> TelephonyProvider:
    choice = os.getenv("MEDSHIELD_TELEPHONY_PROVIDER", "").strip().lower()
    if choice == "twilio":
        prov = TwilioTelephonyProvider()
        return prov if prov.is_configured() else UnconfiguredTelephonyProvider()
    if choice == "mock":
        interactive = os.getenv("MEDSHIELD_MOCK_INTERACTIVE", "0").strip() == "1"
        return MockTelephonyProvider(
            outcome=os.getenv("MEDSHIELD_MOCK_CALL_OUTCOME", "success"),
            interactive=interactive,
        )
    return UnconfiguredTelephonyProvider()


class EmergencyVoiceCallManager:
    """Thread-safe call lifecycle manager with idempotency and active-call protection."""

    def __init__(self, provider: Optional[TelephonyProvider] = None) -> None:
        self._lock = threading.Lock()
        self._provider = provider or resolve_telephony_provider_from_env()
        self._calls_by_id: Dict[str, CallRecord] = {}
        self._calls_by_request_id: Dict[str, str] = {}

    @property
    def provider(self) -> TelephonyProvider:
        return self._provider

    def set_provider(self, provider: TelephonyProvider) -> None:
        with self._lock:
            self._provider = provider

    def get_config_summary(self) -> Dict[str, Any]:
        hospital_phone = get_configured_hospital_phone()
        return {
            "provider": self._provider.name,
            "configured": self._provider.is_configured(),
            "missing_env_vars": self._provider.missing_config_keys(),
            "hospital_phone_configured": bool(hospital_phone),
            "sample_hospital_number": hospital_phone,
            "sample_hospital_label": SAMPLE_HOSPITAL_LABEL,
            "is_sample_number": False,
            "supported_languages": list(SUPPORTED_VOICE_LANGUAGES.keys()),
        }

    def initiate_call(
        self,
        *,
        request_id: str,
        user_initiated: bool,
        script_input: VoiceScriptInput,
        destination: str = "",
    ) -> Dict[str, Any]:
        if not user_initiated:
            raise ValueError("Automated calls must be explicitly initiated by user tap (user_initiated=True).")

        clean_req_id = (request_id or "").strip()
        if not clean_req_id:
            raise ValueError("Idempotent request_id is required.")

        clean_dest = _normalize_phone(destination) or get_configured_hospital_phone()
        if not clean_dest:
            raise ValueError("Set the hospital number in Settings (MEDSHIELD_HOSPITAL_PHONE is empty).")
        built = build_emergency_voice_script(script_input)
        if not built["supported"]:
            raise ValueError(built["unsupported_reason"] or "Unsupported voice language.")

        with self._lock:
            existing_call_id = self._calls_by_request_id.get(clean_req_id)
            if existing_call_id and existing_call_id in self._calls_by_id:
                existing = self._calls_by_id[existing_call_id]
                out = existing.to_public_dict()
                out["duplicate_prevented"] = True
                return out

            for existing in self._calls_by_id.values():
                if existing.destination == clean_dest and existing.status in ACTIVE_STATES:
                    out = existing.to_public_dict()
                    out["duplicate_prevented"] = True
                    return out

            call_id = f"ecall-{uuid.uuid4().hex[:12]}"
            v_slug = resolve_village_slug(script_input.village)
            wav_path = get_village_wav_path(v_slug) if v_slug else None
            record = CallRecord(
                call_id=call_id,
                request_id=clean_req_id,
                destination=clean_dest,
                provider=self._provider.name,
                language=built["language"],
                tts_locale=built["tts_locale"],
                voice_script=built["script"],
                village=VILLAGE_SLUGS.get(v_slug, script_input.village) if v_slug else script_input.village,
                village_slug=v_slug,
                audio_url=f"/v1/emergency-call/audio/{v_slug}.wav" if wav_path else None,
                is_simulation=(self._provider.name == "mock"),
            )
            record.events.append(f"{record.created_at}:initiated")
            self._calls_by_id[call_id] = record
            self._calls_by_request_id[clean_req_id] = call_id

        self._provider.start_outbound_call(record, self)
        out = record.to_public_dict()
        out["duplicate_prevented"] = False
        return out

    def get_call(self, call_id: str) -> Optional[CallRecord]:
        with self._lock:
            return self._calls_by_id.get(call_id)

    def get_latest_call(self) -> Optional[CallRecord]:
        with self._lock:
            if not self._calls_by_id:
                return None
            return list(self._calls_by_id.values())[-1]

    def answer_simulated_call(self, call_id: str) -> Optional[CallRecord]:
        with self._lock:
            record = self._calls_by_id.get(call_id)
            if not record:
                return None
            if record.status != "ringing":
                raise ValueError(f"Cannot answer call in state '{record.status}'; expected 'ringing'.")
            record.transition("answered")
            record.transition("playing_message")
            return record

    def complete_simulated_playback(self, call_id: str) -> Optional[CallRecord]:
        with self._lock:
            record = self._calls_by_id.get(call_id)
            if not record:
                return None
            if record.status not in {"answered", "playing_message"}:
                raise ValueError(f"Cannot complete playback in state '{record.status}'; call must be answered first.")
            record.transition("playback_completed")
            record.transition("disconnected")
            return record

    def fail_simulated_call(
        self, call_id: str, outcome: str = "rejected", reason: Optional[str] = None
    ) -> Optional[CallRecord]:
        with self._lock:
            record = self._calls_by_id.get(call_id)
            if not record:
                return None
            if record.status in TERMINAL_STATES:
                return record
            allowed = {
                "rejected",
                "busy",
                "no_answer",
                "network_failure",
                "provider_failure",
            }
            next_state = outcome if outcome in allowed else "rejected"
            record.transition(next_state, reason or f"Simulated receiver outcome: {next_state}")
            return record

    def handle_provider_status_callback(self, call_id: str, provider_status: str) -> Optional[CallRecord]:
        with self._lock:
            record = self._calls_by_id.get(call_id)
            if not record:
                return None
            norm = (provider_status or "").strip().lower()
            if norm in {"initiated", "queued"}:
                record.transition("initiated")
            elif norm == "ringing":
                record.transition("ringing")
            elif norm in {"in-progress", "answered"}:
                record.transition("answered")
                record.transition("playing_message")
            elif norm == "completed":
                if not record.playback_confirmed:
                    record.transition("playback_completed")
                record.transition("disconnected")
            elif norm == "busy":
                record.transition("busy", "Hospital line busy.")
            elif norm == "no-answer":
                record.transition("no_answer", "No answer from hospital.")
            elif norm in {"canceled", "rejected"}:
                record.transition("rejected", "Call was rejected or canceled.")
            elif norm == "failed":
                record.transition("provider_failure", "Telephony provider failed to complete call.")
            return record
