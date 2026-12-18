"""BLE GATT protocol, encrypted/authenticated frame envelope, and payload contracts."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

MEDSHIELD_BLE_SERVICE_UUID = "9b2a0001-7c4e-4b3a-9e12-5d8f00000001"
MEDSHIELD_BLE_CMD_CHAR_UUID = "9b2a0002-7c4e-4b3a-9e12-5d8f00000002"
MEDSHIELD_BLE_STATUS_CHAR_UUID = "9b2a0003-7c4e-4b3a-9e12-5d8f00000003"


@dataclass
class EmergencyGatewayPayload:
    request_id: str
    hospital_number: str
    danger_sign: str
    language: str
    voice_script: str
    asha_id: str
    patient_name: Optional[str] = None
    member_id: Optional[str] = None
    age_label: Optional[str] = None
    village: Optional[str] = None
    section_ids: List[str] = field(default_factory=list)
    verified_details: Optional[str] = None
    user_initiated: bool = True

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "request_id": self.request_id,
            "hospital_number": self.hospital_number,
            "danger_sign": self.danger_sign,
            "language": self.language,
            "voice_script": self.voice_script,
            "asha_id": self.asha_id,
            "user_initiated": self.user_initiated,
        }
        if self.patient_name:
            out["patient_name"] = self.patient_name
        if self.member_id:
            out["member_id"] = self.member_id
        if self.age_label:
            out["age_label"] = self.age_label
        if self.village:
            out["village"] = self.village
        if self.section_ids:
            out["section_ids"] = list(self.section_ids)
        if self.verified_details:
            out["verified_details"] = self.verified_details
        return out

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EmergencyGatewayPayload":
        return cls(
            request_id=str(data["request_id"]),
            hospital_number=str(data["hospital_number"]),
            danger_sign=str(data["danger_sign"]),
            language=str(data.get("language", "english")),
            voice_script=str(data["voice_script"]),
            asha_id=str(data.get("asha_id", "ASHA-LOCAL")),
            patient_name=data.get("patient_name"),
            member_id=data.get("member_id"),
            age_label=data.get("age_label"),
            village=data.get("village"),
            section_ids=list(data.get("section_ids") or []),
            verified_details=data.get("verified_details"),
            user_initiated=bool(data.get("user_initiated", False)),
        )


def _derive_keystream(shared_key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = bytearray()
    counter = 0
    while len(blocks) < length:
        ctr_bytes = counter.to_bytes(4, "big")
        blocks.extend(hashlib.sha256(shared_key + nonce + ctr_bytes).digest())
        counter += 1
    return bytes(blocks[:length])


def encrypt_ble_frame(
    payload: Dict[str, Any],
    shared_key: bytes,
    gateway_id: str,
) -> Dict[str, str]:
    """Produce an authenticated encrypted BLE frame (HMAC-SHA256 + SHA256-CTR stream)."""
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    nonce = secrets.token_bytes(16)
    stream = _derive_keystream(shared_key, nonce, len(plaintext))
    ciphertext = bytes(a ^ b for a, b in zip(plaintext, stream, strict=False))
    mac_input = gateway_id.encode("utf-8") + nonce + ciphertext
    tag = hmac.new(shared_key, mac_input, hashlib.sha256).digest()
    return {
        "v": "1",
        "gateway_id": gateway_id,
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
    }


def decrypt_ble_frame(
    frame: Dict[str, str],
    shared_key: bytes,
    expected_gateway_id: str,
) -> Dict[str, Any]:
    """Verify gateway identity + HMAC tag and decrypt a BLE frame."""
    if frame.get("gateway_id") != expected_gateway_id:
        raise ValueError("Gateway identity mismatch.")
    nonce = base64.b64decode(frame["nonce"])
    ciphertext = base64.b64decode(frame["ciphertext"])
    tag = base64.b64decode(frame["tag"])
    mac_input = expected_gateway_id.encode("utf-8") + nonce + ciphertext
    expected_tag = hmac.new(shared_key, mac_input, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("BLE frame authentication tag invalid.")
    stream = _derive_keystream(shared_key, nonce, len(ciphertext))
    plaintext = bytes(a ^ b for a, b in zip(ciphertext, stream, strict=False))
    return json.loads(plaintext.decode("utf-8"))
