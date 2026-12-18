"""Pure constants, token crypto, validation, and receipt helpers for the SQLite sync store."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from data_engine.service import ResourceNotFoundError, VisitDataService

VALID_ALERT_STATUSES = {"open", "acknowledged", "referred", "resolved"}
VALID_TASK_STATUSES = {"PENDING", "OVERDUE", "RESCHEDULED", "COMPLETED"}
ALLOWED_TASK_TRANSITIONS = {
    "PENDING": {"PENDING", "OVERDUE", "RESCHEDULED", "COMPLETED"},
    "OVERDUE": {"OVERDUE", "RESCHEDULED", "COMPLETED"},
    "RESCHEDULED": {"RESCHEDULED", "OVERDUE", "COMPLETED"},
    "COMPLETED": {"COMPLETED"},
}
FORBIDDEN_CREDENTIAL_KEYS = {
    "password",
    "token",
    "access_token",
    "secret",
    "pin",
    "credential",
}


class SyncAuthError(PermissionError):
    """Raised when sync token is missing, malformed, expired, or forged."""


def _utc_now_iso() -> str:
    """Return current UTC timestamp formatted with trailing Z."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _canonical_json(data: Dict[str, Any]) -> str:
    """Serialize dict deterministically with sorted keys for hashing and signing."""
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def hash_payload(payload: Dict[str, Any]) -> str:
    """Compute SHA-256 hex digest of a canonicalized operation payload."""
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def build_signed_sync_token(
    secret: bytes,
    asha_id: str,
    asha_name: str,
    ttl_seconds: int = 12 * 3600,
) -> Dict[str, Any]:
    """Create a signed HMAC-SHA256 bearer sync token payload and metadata."""
    now = int(time.time())
    exp = now + ttl_seconds
    payload = {
        "sub": asha_id,
        "name": asha_name,
        "iat": now,
        "exp": exp,
        "scope": "sync",
    }
    body_bytes = base64.urlsafe_b64encode(_canonical_json(payload).encode("utf-8"))
    sig = hmac.new(secret, body_bytes, hashlib.sha256).hexdigest()
    token = f"{body_bytes.decode('ascii')}.{sig}"
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": datetime.fromtimestamp(exp, tz=timezone.utc).isoformat().replace("+00:00", "Z"),
        "asha_id": asha_id,
    }


def decode_and_verify_sync_token(secret: bytes, auth_header: Optional[str]) -> Dict[str, Any]:
    """Verify Authorization Bearer HMAC signature, expiry, and subject claim."""
    if not auth_header or not auth_header.lower().startswith("bearer "):
        raise SyncAuthError("Missing or malformed Authorization Bearer token.")
    raw_token = auth_header[7:].strip()
    parts = raw_token.split(".")
    if len(parts) != 2:
        raise SyncAuthError("Malformed sync token format.")
    body_b64, sig_hex = parts
    expected_sig = hmac.new(secret, body_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig_hex, expected_sig):
        raise SyncAuthError("Invalid sync token signature.")
    try:
        payload = json.loads(base64.urlsafe_b64decode(body_b64.encode("ascii")).decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise SyncAuthError("Corrupted sync token payload.") from exc

    if int(payload.get("exp", 0)) < int(time.time()):
        raise SyncAuthError("Sync token expired. Please authenticate again.")
    if not payload.get("sub"):
        raise SyncAuthError("Sync token missing subject.")
    return payload


def rejected_receipt(op_id: str, op_type: str, entity_key: str, detail: str) -> Dict[str, Any]:
    """Build a standardized rejected sync receipt."""
    return {
        "operation_id": op_id,
        "operation_type": op_type,
        "entity_key": entity_key,
        "status": "rejected",
        "detail": detail,
    }


def accepted_receipt(op_id: str, op_type: str, entity_key: str, server_ack_id: str) -> Dict[str, Any]:
    """Build a standardized accepted sync receipt."""
    return {
        "operation_id": op_id,
        "operation_type": op_type,
        "entity_key": entity_key,
        "status": "accepted",
        "server_ack_id": server_ack_id,
    }


def conflict_receipt(
    op_id: str,
    op_type: str,
    entity_key: str,
    detail: str,
    server_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a standardized conflict sync receipt."""
    out: Dict[str, Any] = {
        "operation_id": op_id,
        "operation_type": op_type,
        "entity_key": entity_key,
        "status": "conflict",
        "detail": detail,
    }
    if server_state is not None:
        out["server_state"] = server_state
    return out


def validate_batch_op_envelope(
    op: Dict[str, Any],
    token_asha_id: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[str, str, str, Dict[str, Any]]]]:
    """Validate batch operation envelope, ASHA ownership, and credential prohibition."""
    op_id = str(op.get("operation_id", "")).strip()
    op_type = str(op.get("operation_type", "")).strip()
    entity_key = str(op.get("entity_key", "")).strip()
    op_asha_id = str(op.get("asha_id", "")).strip()
    payload = op.get("payload") or {}

    if not op_id or not op_type or not entity_key or not isinstance(payload, dict):
        return (
            rejected_receipt(
                op_id or "unknown",
                op_type or "unknown",
                entity_key or "unknown",
                "Malformed sync operation fields.",
            ),
            None,
        )
    if op_asha_id != token_asha_id:
        return (
            rejected_receipt(
                op_id,
                op_type,
                entity_key,
                f"Authorization denied: operation asha_id '{op_asha_id}' "
                f"does not match authenticated ASHA '{token_asha_id}'.",
            ),
            None,
        )
    if any(k.lower() in FORBIDDEN_CREDENTIAL_KEYS for k in payload.keys()):
        return (
            rejected_receipt(
                op_id,
                op_type,
                entity_key,
                "Credentials or tokens must never be included in sync payloads.",
            ),
            None,
        )
    return None, (op_id, op_type, entity_key, payload)


def check_member_ownership(
    svc: VisitDataService,
    asha_id: str,
    op_id: str,
    op_type: str,
    entity_key: str,
    member_id: str,
) -> Optional[Dict[str, Any]]:
    """Return a rejected receipt if member_id is unknown or belongs to another ASHA."""
    try:
        mem_detail = svc.get_member(member_id)
    except ResourceNotFoundError:
        return rejected_receipt(op_id, op_type, entity_key, f"Unknown member_id '{member_id}'.")
    if mem_detail["member"]["asha_id"] != asha_id:
        return rejected_receipt(
            op_id,
            op_type,
            entity_key,
            f"Authorization denied: member '{member_id}' is not assigned to {asha_id}.",
        )
    return None


def check_household_ownership(
    svc: VisitDataService,
    asha_id: str,
    op_id: str,
    op_type: str,
    entity_key: str,
    household_id: str,
    member_id: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    """Return a rejected receipt if household/member is unknown or unauthorized."""
    try:
        hh = svc.get_household(household_id)
    except ResourceNotFoundError:
        return rejected_receipt(op_id, op_type, entity_key, f"Unknown household_id '{household_id}'.")
    if hh["household"]["asha_id"] != asha_id:
        return rejected_receipt(
            op_id,
            op_type,
            entity_key,
            f"Authorization denied: household '{household_id}' is not assigned to {asha_id}.",
        )
    if member_id:
        try:
            mem = svc.get_member(str(member_id))
        except ResourceNotFoundError:
            return rejected_receipt(op_id, op_type, entity_key, f"Unknown member_id '{member_id}'.")
        if mem["member"]["household_id"] != household_id:
            return rejected_receipt(
                op_id,
                op_type,
                entity_key,
                f"Member '{member_id}' does not belong to household '{household_id}'.",
            )
    return None


def validate_location_coords(
    op_id: str,
    entity_key: str,
    verification_status: str,
    lat: Any,
    lng: Any,
) -> Optional[Dict[str, Any]]:
    """Return a rejected receipt if household location status or coordinates are invalid."""
    if verification_status not in ("LOCATION_MISSING", "UNVERIFIED", "VERIFIED"):
        return rejected_receipt(
            op_id,
            "household_location_upsert",
            entity_key,
            f"Invalid location verification_status '{verification_status}'.",
        )
    if verification_status != "LOCATION_MISSING":
        if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
            return rejected_receipt(
                op_id,
                "household_location_upsert",
                entity_key,
                "Numeric latitude/longitude required for UNVERIFIED or VERIFIED location.",
            )
        if not (-90.0 <= float(lat) <= 90.0 and -180.0 <= float(lng) <= 180.0) or (
            abs(float(lat)) < 1e-6 and abs(float(lng)) < 1e-6
        ):
            return rejected_receipt(
                op_id,
                "household_location_upsert",
                entity_key,
                "Coordinates out of WGS84 range or Null Island (0, 0) rejected.",
            )
    return None


def check_stale_version(
    existing: Optional[Any],
    version: int,
    updated_at: str,
) -> Optional[Tuple[int, str]]:
    """Return (server_version, server_updated_at) if the incoming write is stale."""
    if existing is None:
        return None
    ex_version = int(existing["version"])
    ex_updated = str(existing["updated_at"])
    if ex_version > version or (ex_version == version and ex_updated > updated_at):
        return ex_version, ex_updated
    return None


def parse_geo_group_payload(
    op_id: str,
    entity_key: str,
    payload: Dict[str, Any],
    server_time: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Validate and normalize a geo_group_upsert payload, returning (fields, error_receipt)."""
    group_id = str(payload.get("group_id", "")).strip()
    name = str(payload.get("name", "")).strip()
    radius_km = float(payload.get("radius_km") or 0)
    if not group_id or entity_key != group_id or not name or radius_km <= 0:
        return None, rejected_receipt(
            op_id,
            "geo_group_upsert",
            entity_key,
            "Invalid geo_group payload (group_id, name, positive radius_km required).",
        )
    centroid_lat = payload.get("centroid_lat")
    centroid_lng = payload.get("centroid_lng")
    return {
        "group_id": group_id,
        "name": name,
        "radius_km": radius_km,
        "is_manual": 1 if payload.get("is_manual") else 0,
        "member_household_ids_json": json.dumps(payload.get("member_household_ids") or [], ensure_ascii=False),
        "centroid_lat": float(centroid_lat) if isinstance(centroid_lat, (int, float)) else None,
        "centroid_lng": float(centroid_lng) if isinstance(centroid_lng, (int, float)) else None,
        "version": int(payload.get("version") or 1),
        "created_at": str(payload.get("created_at") or server_time).strip(),
        "updated_at": str(payload.get("updated_at") or server_time).strip(),
    }, None


def parse_route_plan_payload(
    op_id: str,
    entity_key: str,
    payload: Dict[str, Any],
    server_time: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Validate and normalize a route_plan_upsert payload, returning (fields, error_receipt)."""
    route_id = str(payload.get("route_id", "")).strip()
    plan_date = str(payload.get("plan_date", "")).strip()
    name = str(payload.get("name", "")).strip()
    status = str(payload.get("status", "")).strip().upper()
    if (
        not route_id
        or entity_key != route_id
        or not plan_date
        or status not in ("DRAFT", "ACTIVE", "COMPLETED", "ARCHIVED")
    ):
        return None, rejected_receipt(
            op_id,
            "route_plan_upsert",
            entity_key,
            "Invalid route_plan payload (route_id, plan_date, valid status required).",
        )
    return {
        "route_id": route_id,
        "plan_date": plan_date,
        "name": name or route_id,
        "total_km": float(payload.get("total_straight_line_km") or 0),
        "status": status,
        "stops_json": json.dumps(payload.get("stops") or [], ensure_ascii=False),
        "version": int(payload.get("version") or 1),
        "created_at": str(payload.get("created_at") or server_time).strip(),
        "updated_at": str(payload.get("updated_at") or server_time).strip(),
    }, None
