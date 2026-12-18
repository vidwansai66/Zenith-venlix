"""Operation-handler mixin for ServerSyncStore batch sync operations."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable, Dict, Optional

from api.sync_utils import (
    ALLOWED_TASK_TRANSITIONS,
    VALID_ALERT_STATUSES,
    VALID_TASK_STATUSES,
    accepted_receipt,
    check_household_ownership,
    check_member_ownership,
    check_stale_version,
    conflict_receipt,
    parse_geo_group_payload,
    parse_route_plan_payload,
    rejected_receipt,
    validate_location_coords,
)
from data_engine.service import VisitDataService


class SyncOperationHandlers:
    """Mixin implementing idempotent per-operation sync handlers on SQLite connections."""

    def _record_op(
        self,
        conn: sqlite3.Connection,
        op_id: str,
        op_type: str,
        entity_key: str,
        asha_id: str,
        payload_hash: str,
        status: str,
        server_ack_id: Optional[str],
        detail: Optional[str],
        received_at: str,
    ) -> None:
        """Insert a processed sync operation audit row into synced_operations."""
        conn.execute(
            """INSERT INTO synced_operations (
                 operation_id, operation_type, entity_key, asha_id, payload_hash,
                 result_status, server_ack_id, detail, received_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);""",
            (op_id, op_type, entity_key, asha_id, payload_hash, status, server_ack_id, detail, received_at),
        )

    def _finish_accepted(
        self,
        conn: sqlite3.Connection,
        op_id: str,
        op_type: str,
        entity_key: str,
        asha_id: str,
        payload_hash: str,
        ack_id: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Record an accepted operation and return its acknowledgement receipt."""
        self._record_op(conn, op_id, op_type, entity_key, asha_id, payload_hash, "accepted", ack_id, None, server_time)
        return accepted_receipt(op_id, op_type, entity_key, ack_id)

    def _finish_conflict(
        self,
        conn: sqlite3.Connection,
        op_id: str,
        op_type: str,
        entity_key: str,
        asha_id: str,
        payload_hash: str,
        detail: str,
        server_time: str,
        server_state: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Record a conflict operation and return its conflict receipt."""
        self._record_op(conn, op_id, op_type, entity_key, asha_id, payload_hash, "conflict", None, detail, server_time)
        return conflict_receipt(op_id, op_type, entity_key, detail, server_state)

    def _finish_duplicate(
        self,
        conn: sqlite3.Connection,
        op_id: str,
        op_type: str,
        entity_key: str,
        asha_id: str,
        payload_hash: str,
        ack_id: str,
        record_detail: str,
        receipt_detail: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Record an idempotent duplicate operation and return its duplicate receipt."""
        self._record_op(
            conn, op_id, op_type, entity_key, asha_id, payload_hash, "duplicate", ack_id, record_detail, server_time
        )
        return {
            "operation_id": op_id,
            "operation_type": op_type,
            "entity_key": entity_key,
            "status": "duplicate",
            "server_ack_id": ack_id,
            "detail": receipt_detail,
        }

    def _apply_visit_completion(
        self,
        conn: sqlite3.Connection,
        svc: VisitDataService,
        get_asha_visit_keys: Callable[[], Dict[str, Dict[str, Any]]],
        asha_id: str,
        op_id: str,
        entity_key: str,
        payload: Dict[str, Any],
        payload_hash: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Validate and persist a visit_completion operation."""
        member_id = str(payload.get("member_id", "")).strip()
        due_item = str(payload.get("due_item", "")).strip()
        completed_at = str(payload.get("completed_at", "")).strip() or server_time
        notes = payload.get("notes")
        visit_key = f"{member_id}::{due_item}"

        if not member_id or not due_item or entity_key != visit_key:
            return rejected_receipt(
                op_id,
                "visit_completion",
                entity_key,
                "Invalid visit_completion payload or entity_key mismatch.",
            )
        err = check_member_ownership(svc, asha_id, op_id, "visit_completion", entity_key, member_id)
        if err is not None:
            return err
        _ = get_asha_visit_keys()

        existing = conn.execute(
            "SELECT operation_id, asha_id, completed_at, notes FROM synced_visit_completions WHERE visit_key = ?;",
            (visit_key,),
        ).fetchone()
        if existing is not None:
            detail = (
                f"Conflict: visit '{visit_key}' was already completed on server by operation "
                f"{existing['operation_id']} at {existing['completed_at']}."
            )
            return self._finish_conflict(
                conn, op_id, "visit_completion", entity_key, asha_id, payload_hash, detail, server_time, dict(existing)
            )

        ack_id = f"ACK-VC-{op_id[-12:]}"
        conn.execute(
            """INSERT INTO synced_visit_completions (
                 visit_key, operation_id, member_id, due_item, asha_id, completed_at, notes, recorded_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);""",
            (visit_key, op_id, member_id, due_item, asha_id, completed_at, notes, server_time),
        )
        return self._finish_accepted(
            conn, op_id, "visit_completion", entity_key, asha_id, payload_hash, ack_id, server_time
        )

    def _apply_alert_status(
        self,
        conn: sqlite3.Connection,
        svc: VisitDataService,
        asha_id: str,
        op_id: str,
        entity_key: str,
        payload: Dict[str, Any],
        payload_hash: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Validate and persist an alert_status_update operation."""
        alert_id = str(payload.get("alert_id", "")).strip()
        status = str(payload.get("status", "")).strip()
        member_id = payload.get("member_id")
        household_id = payload.get("household_id")
        updated_at = str(payload.get("updated_at") or payload.get("client_updated_at") or server_time).strip()

        if not alert_id or entity_key != alert_id or status not in VALID_ALERT_STATUSES:
            return rejected_receipt(
                op_id, "alert_status_update", entity_key, "Invalid alert_id or unsupported alert status."
            )
        if member_id:
            err = check_member_ownership(svc, asha_id, op_id, "alert_status_update", entity_key, str(member_id))
            if err is not None:
                return err

        existing = conn.execute(
            "SELECT operation_id, status, updated_at FROM synced_alert_acknowledgements WHERE alert_id = ?;",
            (alert_id,),
        ).fetchone()
        if existing is not None and str(existing["updated_at"]) > updated_at:
            detail = (
                f"Conflict: alert '{alert_id}' has a newer server update ({existing['updated_at']}) "
                f"than client operation ({updated_at})."
            )
            return self._finish_conflict(
                conn,
                op_id,
                "alert_status_update",
                entity_key,
                asha_id,
                payload_hash,
                detail,
                server_time,
                dict(existing),
            )

        ack_id = f"ACK-ALT-{op_id[-12:]}"
        conn.execute(
            """INSERT OR REPLACE INTO synced_alert_acknowledgements (
                 alert_id, operation_id, asha_id, member_id, household_id, status, updated_at, recorded_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);""",
            (alert_id, op_id, asha_id, member_id, household_id, status, updated_at, server_time),
        )
        return self._finish_accepted(
            conn, op_id, "alert_status_update", entity_key, asha_id, payload_hash, ack_id, server_time
        )

    def _apply_followup_note(
        self,
        conn: sqlite3.Connection,
        svc: VisitDataService,
        asha_id: str,
        op_id: str,
        entity_key: str,
        payload: Dict[str, Any],
        payload_hash: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Validate and persist a followup_note operation."""
        note_id = str(payload.get("note_id", "")).strip()
        household_id = str(payload.get("household_id", "")).strip()
        member_id = payload.get("member_id")
        note_text = str(payload.get("note_text", "")).strip()
        note_language = str(payload.get("note_language", "en")).strip() or "en"
        created_at = str(payload.get("created_at", "")).strip() or server_time

        if not note_id or entity_key != note_id or not household_id or not note_text:
            return rejected_receipt(
                op_id,
                "followup_note",
                entity_key,
                "Invalid followup_note payload (note_id, household_id, note_text required).",
            )
        err = check_household_ownership(svc, asha_id, op_id, "followup_note", entity_key, household_id, member_id)
        if err is not None:
            return err

        existing = conn.execute(
            "SELECT operation_id, created_at FROM synced_followup_notes WHERE note_id = ?;",
            (note_id,),
        ).fetchone()
        if existing is not None:
            detail = f"Conflict: follow-up note '{note_id}' already exists from operation {existing['operation_id']}."
            return self._finish_conflict(
                conn, op_id, "followup_note", entity_key, asha_id, payload_hash, detail, server_time, dict(existing)
            )

        ack_id = f"ACK-FN-{op_id[-12:]}"
        conn.execute(
            """INSERT INTO synced_followup_notes (
                 note_id, operation_id, asha_id, household_id, member_id,
                 note_text, note_language, created_at, recorded_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);""",
            (note_id, op_id, asha_id, household_id, member_id, note_text, note_language, created_at, server_time),
        )
        return self._finish_accepted(
            conn, op_id, "followup_note", entity_key, asha_id, payload_hash, ack_id, server_time
        )

    def _apply_followup_task(
        self,
        conn: sqlite3.Connection,
        svc: VisitDataService,
        asha_id: str,
        op_id: str,
        entity_key: str,
        payload: Dict[str, Any],
        payload_hash: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Validate and persist a followup_task_upsert operation."""
        task_id = str(payload.get("task_id", "")).strip()
        household_id = str(payload.get("household_id", "")).strip()
        member_id = payload.get("member_id")
        source_record_id = payload.get("source_record_id")
        title = str(payload.get("title") or payload.get("reason") or "Follow-up Task").strip()
        due_date = str(payload.get("due_date", "")).strip()
        status = str(payload.get("status", "")).strip().upper()
        reason = str(payload.get("reason", "")).strip()
        rescheduled_date = payload.get("rescheduled_date")
        reschedule_reason = payload.get("reschedule_reason")
        completed_at = payload.get("completed_at")
        actor_id = str(payload.get("actor_id") or asha_id).strip()
        try:
            version = int(payload.get("version", 1))
        except (TypeError, ValueError):
            version = -1
        created_at = str(payload.get("created_at") or server_time).strip()
        updated_at = str(payload.get("updated_at") or payload.get("client_updated_at") or server_time).strip()

        if (
            not task_id
            or entity_key != task_id
            or not household_id
            or not due_date
            or status not in VALID_TASK_STATUSES
            or not reason
            or version < 1
        ):
            return rejected_receipt(op_id, "followup_task_upsert", entity_key, "Invalid followup_task payload fields.")
        err = check_household_ownership(
            svc, asha_id, op_id, "followup_task_upsert", entity_key, household_id, member_id
        )
        if err is not None:
            return err

        existing = conn.execute("SELECT * FROM synced_followup_tasks WHERE task_id = ?;", (task_id,)).fetchone()
        if existing is not None:
            ex_version = int(existing["version"])
            ex_status = str(existing["status"])
            ex_updated = str(existing["updated_at"])
            allowed_next = ALLOWED_TASK_TRANSITIONS.get(ex_status, set())
            if (
                ex_version > version
                or (ex_version == version and ex_updated > updated_at)
                or status not in allowed_next
            ):
                detail = (
                    f"Conflict: task '{task_id}' on server is v{ex_version} ({ex_status}, {ex_updated}), "
                    f"cannot overwrite with v{version} ({status}, {updated_at})."
                )
                return self._finish_conflict(
                    conn,
                    op_id,
                    "followup_task_upsert",
                    entity_key,
                    asha_id,
                    payload_hash,
                    detail,
                    server_time,
                    dict(existing),
                )

        ack_id = f"ACK-FT-{op_id[-12:]}"
        conn.execute(
            """INSERT OR REPLACE INTO synced_followup_tasks (
                 task_id, operation_id, asha_id, household_id, member_id, source_record_id,
                 title, due_date, status, reason, rescheduled_date, reschedule_reason,
                 completed_at, actor_id, version, created_at, updated_at, recorded_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);""",
            (
                task_id,
                op_id,
                asha_id,
                household_id,
                str(member_id) if member_id else None,
                str(source_record_id) if source_record_id else None,
                title,
                due_date,
                status,
                reason,
                str(rescheduled_date) if rescheduled_date else None,
                str(reschedule_reason) if reschedule_reason else None,
                str(completed_at) if completed_at else None,
                actor_id,
                version,
                created_at,
                updated_at,
                server_time,
            ),
        )
        return self._finish_accepted(
            conn, op_id, "followup_task_upsert", entity_key, asha_id, payload_hash, ack_id, server_time
        )

    def _apply_care_event(
        self,
        conn: sqlite3.Connection,
        svc: VisitDataService,
        asha_id: str,
        op_id: str,
        entity_key: str,
        payload: Dict[str, Any],
        payload_hash: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Validate and persist a care_event_record operation."""
        event_id = str(payload.get("event_id", "")).strip()
        household_id = str(payload.get("household_id", "")).strip()
        member_id = payload.get("member_id")
        event_type = str(payload.get("event_type", "")).strip()
        raw_ev_payload = payload.get("event_payload")
        occurred_at = str(payload.get("occurred_at", "")).strip() or server_time
        created_at = str(payload.get("created_at", "")).strip() or server_time
        actor_id = str(payload.get("actor_id") or asha_id).strip()
        source_reference = payload.get("source_reference")

        if not event_id or entity_key != event_id or not household_id or not event_type:
            return rejected_receipt(
                op_id,
                "care_event_record",
                entity_key,
                "Invalid care_event payload (event_id, household_id, event_type required).",
            )
        err = check_household_ownership(svc, asha_id, op_id, "care_event_record", entity_key, household_id)
        if err is not None:
            return err

        existing = conn.execute(
            "SELECT operation_id FROM synced_care_events WHERE event_id = ?;", (event_id,)
        ).fetchone()
        if existing is not None:
            ack_id = f"ACK-CE-{op_id[-12:]}"
            return self._finish_duplicate(
                conn,
                op_id,
                "care_event_record",
                entity_key,
                asha_id,
                payload_hash,
                ack_id,
                "Care event already recorded.",
                "Care event already recorded (idempotent duplicate).",
                server_time,
            )

        ev_json = (
            raw_ev_payload if isinstance(raw_ev_payload, str) else json.dumps(raw_ev_payload or {}, ensure_ascii=False)
        )
        ack_id = f"ACK-CE-{op_id[-12:]}"
        conn.execute(
            """INSERT INTO synced_care_events (
                 event_id, operation_id, asha_id, household_id, member_id,
                 event_type, event_payload, occurred_at, created_at, actor_id, source_reference, recorded_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);""",
            (
                event_id,
                op_id,
                asha_id,
                household_id,
                str(member_id) if member_id else None,
                event_type,
                ev_json,
                occurred_at,
                created_at,
                actor_id,
                str(source_reference) if source_reference else None,
                server_time,
            ),
        )
        return self._finish_accepted(
            conn, op_id, "care_event_record", entity_key, asha_id, payload_hash, ack_id, server_time
        )

    def _apply_document_verification_audit(
        self,
        conn: sqlite3.Connection,
        svc: VisitDataService,
        asha_id: str,
        op_id: str,
        entity_key: str,
        payload: Dict[str, Any],
        payload_hash: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Validate and persist a human-verified OCR observation operation."""
        observation_id = str(payload.get("observation_id", "")).strip()
        document_id = str(payload.get("document_id", "")).strip()
        household_id = str(payload.get("household_id", "")).strip()
        member_id = payload.get("member_id")
        image_sha256 = payload.get("image_sha256")
        field_key = str(payload.get("field_key", "")).strip()
        field_label = str(payload.get("field_label", "")).strip()
        extracted_raw_value = payload.get("extracted_raw_value")
        verified_value = str(payload.get("verified_value", "")).strip()
        unit = payload.get("unit")
        verification_status = str(payload.get("verification_status", "")).strip().upper()
        ocr_confidence = payload.get("ocr_confidence")
        source_line_ref = payload.get("source_line_ref")
        verified_by = str(payload.get("verified_by") or asha_id).strip()
        verified_at = str(payload.get("verified_at") or server_time).strip()

        if (
            not observation_id
            or entity_key != observation_id
            or not document_id
            or not household_id
            or not field_key
            or not verified_value
        ):
            return rejected_receipt(
                op_id,
                "document_verification_audit",
                entity_key,
                "Invalid document verification payload "
                "(observation_id, document_id, household_id, field_key, verified_value required).",
            )
        if verification_status not in ("CONFIRMED", "CORRECTED"):
            return rejected_receipt(
                op_id,
                "document_verification_audit",
                entity_key,
                f"Human verification required: verification_status '{verification_status}' "
                "cannot sync as trusted data.",
            )
        err = check_household_ownership(svc, asha_id, op_id, "document_verification_audit", entity_key, household_id)
        if err is not None:
            return err

        existing = conn.execute(
            "SELECT operation_id FROM synced_verified_observations WHERE observation_id = ?;",
            (observation_id,),
        ).fetchone()
        if existing is not None:
            ack_id = f"ACK-DOC-{op_id[-12:]}"
            return self._finish_duplicate(
                conn,
                op_id,
                "document_verification_audit",
                entity_key,
                asha_id,
                payload_hash,
                ack_id,
                "Verified observation already synced.",
                "Verified observation already synced (idempotent duplicate).",
                server_time,
            )

        ack_id = f"ACK-DOC-{op_id[-12:]}"
        conn.execute(
            """INSERT INTO synced_verified_observations (
                 observation_id, operation_id, document_id, household_id, member_id, asha_id,
                 image_sha256, field_key, field_label, extracted_raw_value, verified_value, unit,
                 verification_status, ocr_confidence, source_line_ref, verified_by, verified_at, recorded_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);""",
            (
                observation_id,
                op_id,
                document_id,
                household_id,
                str(member_id) if member_id else None,
                asha_id,
                str(image_sha256) if image_sha256 else None,
                field_key,
                field_label or field_key,
                str(extracted_raw_value) if extracted_raw_value is not None else None,
                verified_value,
                str(unit) if unit else None,
                verification_status,
                float(ocr_confidence) if isinstance(ocr_confidence, (int, float)) else None,
                str(source_line_ref) if source_line_ref else None,
                verified_by,
                verified_at,
                server_time,
            ),
        )
        return self._finish_accepted(
            conn, op_id, "document_verification_audit", entity_key, asha_id, payload_hash, ack_id, server_time
        )

    def _apply_household_location_upsert(
        self,
        conn: sqlite3.Connection,
        svc: VisitDataService,
        asha_id: str,
        op_id: str,
        entity_key: str,
        payload: Dict[str, Any],
        payload_hash: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Validate and persist a household_location_upsert operation."""
        household_id = str(payload.get("household_id", "")).strip()
        verification_status = str(payload.get("verification_status", "")).strip().upper()
        lat = payload.get("latitude")
        lng = payload.get("longitude")
        accuracy_m = payload.get("accuracy_m")
        capture_source = payload.get("capture_source")
        captured_at = payload.get("captured_at")
        captured_by = payload.get("captured_by") or asha_id
        verified_by = payload.get("verified_by")
        verified_at = payload.get("verified_at")
        device_ref = payload.get("device_ref")
        correction_reason = payload.get("correction_reason")
        version = int(payload.get("version") or 1)
        updated_at = str(payload.get("updated_at") or server_time).strip()

        if not household_id or entity_key != household_id:
            return rejected_receipt(
                op_id,
                "household_location_upsert",
                entity_key,
                "Invalid household_location payload (household_id mismatch).",
            )
        err = validate_location_coords(op_id, entity_key, verification_status, lat, lng)
        if err is not None:
            return err
        err = check_household_ownership(svc, asha_id, op_id, "household_location_upsert", entity_key, household_id)
        if err is not None:
            return err

        existing = conn.execute(
            "SELECT * FROM synced_household_locations WHERE household_id = ?;", (household_id,)
        ).fetchone()
        stale = check_stale_version(existing, version, updated_at)
        if stale is not None:
            ex_version, ex_updated = stale
            detail = (
                f"Conflict: location for '{household_id}' on server is v{ex_version} "
                f"({ex_updated}), cannot overwrite with v{version} ({updated_at})."
            )
            return self._finish_conflict(
                conn,
                op_id,
                "household_location_upsert",
                entity_key,
                asha_id,
                payload_hash,
                detail,
                server_time,
                {
                    "household_id": household_id,
                    "verification_status": existing["verification_status"],
                    "version": ex_version,
                    "updated_at": ex_updated,
                },
            )

        ack_id = f"ACK-LOC-{op_id[-12:]}"
        conn.execute(
            """INSERT OR REPLACE INTO synced_household_locations (
                 household_id, operation_id, asha_id, latitude, longitude, accuracy_m,
                 captured_at, capture_source, verification_status, captured_by, verified_by,
                 verified_at, device_ref, correction_reason, version, updated_at, recorded_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);""",
            (
                household_id,
                op_id,
                asha_id,
                float(lat) if isinstance(lat, (int, float)) else None,
                float(lng) if isinstance(lng, (int, float)) else None,
                float(accuracy_m) if isinstance(accuracy_m, (int, float)) else None,
                str(captured_at) if captured_at else None,
                str(capture_source) if capture_source else None,
                verification_status,
                str(captured_by) if captured_by else None,
                str(verified_by) if verified_by else None,
                str(verified_at) if verified_at else None,
                str(device_ref) if device_ref else None,
                str(correction_reason) if correction_reason else None,
                version,
                updated_at,
                server_time,
            ),
        )
        return self._finish_accepted(
            conn, op_id, "household_location_upsert", entity_key, asha_id, payload_hash, ack_id, server_time
        )

    def _apply_geo_group_upsert(
        self,
        conn: sqlite3.Connection,
        asha_id: str,
        op_id: str,
        entity_key: str,
        payload: Dict[str, Any],
        payload_hash: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Validate and persist a geo_group_upsert operation."""
        fields, err = parse_geo_group_payload(op_id, entity_key, payload, server_time)
        if err is not None or fields is None:
            return err  # type: ignore[return-value]

        existing = conn.execute(
            "SELECT version, updated_at FROM synced_geo_groups WHERE group_id = ?;", (fields["group_id"],)
        ).fetchone()
        stale = check_stale_version(existing, fields["version"], fields["updated_at"])
        if stale is not None:
            ex_version, ex_updated = stale
            detail = f"Conflict: geo_group '{fields['group_id']}' on server is v{ex_version} ({ex_updated})."
            return self._finish_conflict(
                conn, op_id, "geo_group_upsert", entity_key, asha_id, payload_hash, detail, server_time
            )

        ack_id = f"ACK-GRP-{op_id[-12:]}"
        conn.execute(
            """INSERT OR REPLACE INTO synced_geo_groups (
                 group_id, operation_id, asha_id, name, radius_km, is_manual,
                 member_household_ids_json, centroid_lat, centroid_lng,
                 version, created_at, updated_at, recorded_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);""",
            (
                fields["group_id"],
                op_id,
                asha_id,
                fields["name"],
                fields["radius_km"],
                fields["is_manual"],
                fields["member_household_ids_json"],
                fields["centroid_lat"],
                fields["centroid_lng"],
                fields["version"],
                fields["created_at"],
                fields["updated_at"],
                server_time,
            ),
        )
        return self._finish_accepted(
            conn, op_id, "geo_group_upsert", entity_key, asha_id, payload_hash, ack_id, server_time
        )

    def _apply_route_plan_upsert(
        self,
        conn: sqlite3.Connection,
        asha_id: str,
        op_id: str,
        entity_key: str,
        payload: Dict[str, Any],
        payload_hash: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Validate and persist a route_plan_upsert operation."""
        fields, err = parse_route_plan_payload(op_id, entity_key, payload, server_time)
        if err is not None or fields is None:
            return err  # type: ignore[return-value]

        existing = conn.execute(
            "SELECT version, updated_at FROM synced_route_plans WHERE route_id = ?;", (fields["route_id"],)
        ).fetchone()
        stale = check_stale_version(existing, fields["version"], fields["updated_at"])
        if stale is not None:
            ex_version, ex_updated = stale
            detail = f"Conflict: route_plan '{fields['route_id']}' on server is v{ex_version} ({ex_updated})."
            return self._finish_conflict(
                conn, op_id, "route_plan_upsert", entity_key, asha_id, payload_hash, detail, server_time
            )

        ack_id = f"ACK-RTE-{op_id[-12:]}"
        conn.execute(
            """INSERT OR REPLACE INTO synced_route_plans (
                 route_id, operation_id, asha_id, plan_date, name, total_straight_line_km,
                 clinical_tier_enforced, status, stops_json, version, created_at, updated_at, recorded_at
               ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?);""",
            (
                fields["route_id"],
                op_id,
                asha_id,
                fields["plan_date"],
                fields["name"],
                fields["total_km"],
                fields["status"],
                fields["stops_json"],
                fields["version"],
                fields["created_at"],
                fields["updated_at"],
                server_time,
            ),
        )
        return self._finish_accepted(
            conn, op_id, "route_plan_upsert", entity_key, asha_id, payload_hash, ack_id, server_time
        )
