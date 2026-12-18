"""Persistent server-side SQLite sync store and HMAC token auth for /v1/data/sync/*.

Never modifies original datasets in data/ or submission/ files.
"""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from api.sync_handlers import SyncOperationHandlers
from api.sync_utils import (
    ALLOWED_TASK_TRANSITIONS,
    FORBIDDEN_CREDENTIAL_KEYS,
    VALID_ALERT_STATUSES,
    VALID_TASK_STATUSES,
    SyncAuthError,
    _canonical_json,
    _utc_now_iso,
    build_signed_sync_token,
    decode_and_verify_sync_token,
    hash_payload,
    rejected_receipt,
    validate_batch_op_envelope,
)
from config import FULL_CODE_DIR
from data_engine.service import ResourceNotFoundError, VisitDataService

DEFAULT_SYNC_DB_PATH = FULL_CODE_DIR / "submission_dev" / "sync_store.sqlite"

__all__ = [
    "ALLOWED_TASK_TRANSITIONS",
    "DEFAULT_SYNC_DB_PATH",
    "FORBIDDEN_CREDENTIAL_KEYS",
    "ServerSyncStore",
    "SyncAuthError",
    "VALID_ALERT_STATUSES",
    "VALID_TASK_STATUSES",
    "_canonical_json",
    "_utc_now_iso",
]


class ServerSyncStore(SyncOperationHandlers):
    """Thread-safe SQLite store backing idempotent offline-first sync & conflict detection."""

    def __init__(self, db_path: Path = DEFAULT_SYNC_DB_PATH, secret: Optional[str] = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._explicit_secret = secret or os.getenv("SWASTHYA_SYNC_SECRET")
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        schema_sql = Path(__file__).with_name("sync_schema.sql").read_text(encoding="utf-8")
        with self._lock, self._connect() as conn:
            conn.executescript(schema_sql)
            if not self._explicit_secret:
                row = conn.execute("SELECT meta_value FROM sync_server_meta WHERE meta_key = 'hmac_secret';").fetchone()
                if row is None:
                    conn.execute(
                        "INSERT INTO sync_server_meta (meta_key, meta_value) VALUES ('hmac_secret', ?);",
                        (secrets.token_hex(32),),
                    )
            conn.commit()

    def _get_secret(self) -> bytes:
        if self._explicit_secret:
            return self._explicit_secret.encode("utf-8")
        with self._connect() as conn:
            row = conn.execute("SELECT meta_value FROM sync_server_meta WHERE meta_key = 'hmac_secret';").fetchone()
            assert row is not None
            return str(row["meta_value"]).encode("utf-8")

    def issue_sync_token(
        self,
        asha_id: str,
        asha_name: str,
        ttl_seconds: int = 12 * 3600,
    ) -> Dict[str, Any]:
        """Issue a signed bearer token scoped to the given ASHA."""
        return build_signed_sync_token(self._get_secret(), asha_id, asha_name, ttl_seconds)

    def verify_sync_token(self, auth_header: Optional[str]) -> Dict[str, Any]:
        """Validate an Authorization Bearer sync token and return its claims."""
        return decode_and_verify_sync_token(self._get_secret(), auth_header)

    def _lookup_existing_operation(
        self,
        conn: sqlite3.Connection,
        op_id: str,
        op_type: str,
        entity_key: str,
    ) -> Optional[Dict[str, Any]]:
        """Return an idempotent duplicate or stored conflict receipt if op_id already ran."""
        existing_op = conn.execute(
            "SELECT result_status, server_ack_id, detail FROM synced_operations WHERE operation_id = ?;",
            (op_id,),
        ).fetchone()
        if existing_op is None:
            return None
        if str(existing_op["result_status"]) in ("accepted", "duplicate"):
            return {
                "operation_id": op_id,
                "operation_type": op_type,
                "entity_key": entity_key,
                "status": "duplicate",
                "server_ack_id": existing_op["server_ack_id"],
                "detail": "Operation already processed (idempotent duplicate).",
            }
        return {
            "operation_id": op_id,
            "operation_type": op_type,
            "entity_key": entity_key,
            "status": "conflict",
            "detail": existing_op["detail"] or "Conflict already recorded for operation.",
        }

    def _dispatch_operation(
        self,
        conn: sqlite3.Connection,
        svc: VisitDataService,
        get_asha_visit_keys: Callable[[], Dict[str, Dict[str, Any]]],
        token_asha_id: str,
        op_id: str,
        op_type: str,
        entity_key: str,
        payload: Dict[str, Any],
        payload_hash: str,
        server_time: str,
    ) -> Dict[str, Any]:
        """Route a validated sync operation to its matching handler method."""
        if op_type == "visit_completion":
            return self._apply_visit_completion(
                conn, svc, get_asha_visit_keys, token_asha_id, op_id, entity_key, payload, payload_hash, server_time
            )
        handlers_with_svc = {
            "alert_status_update": self._apply_alert_status,
            "followup_note": self._apply_followup_note,
            "followup_task_upsert": self._apply_followup_task,
            "care_event_record": self._apply_care_event,
            "document_verification_audit": self._apply_document_verification_audit,
            "household_location_upsert": self._apply_household_location_upsert,
        }
        if op_type in handlers_with_svc:
            return handlers_with_svc[op_type](
                conn, svc, token_asha_id, op_id, entity_key, payload, payload_hash, server_time
            )
        handlers_no_svc = {
            "geo_group_upsert": self._apply_geo_group_upsert,
            "route_plan_upsert": self._apply_route_plan_upsert,
        }
        if op_type in handlers_no_svc:
            return handlers_no_svc[op_type](conn, token_asha_id, op_id, entity_key, payload, payload_hash, server_time)
        return rejected_receipt(op_id, op_type, entity_key, f"Unsupported operation_type: '{op_type}'.")

    def _record_batch_receipt(
        self,
        receipt: Dict[str, Any],
        counts: Dict[str, int],
        receipts: List[Dict[str, Any]],
    ) -> None:
        """Update batch status counters and append receipt in arrival order."""
        st = receipt["status"]
        if st in counts:
            counts[st] += 1
        else:
            counts["rejected"] += 1
        receipts.append(receipt)

    def process_batch(
        self,
        svc: VisitDataService,
        token_asha_id: str,
        operations: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Validate, deduplicate, and apply a batch of client sync operations atomically."""
        server_time = _utc_now_iso()
        receipts: List[Dict[str, Any]] = []
        counts = {"accepted": 0, "duplicate": 0, "conflict": 0, "rejected": 0}
        visit_list_cache: Optional[Dict[str, Dict[str, Any]]] = None

        def get_asha_visit_keys() -> Dict[str, Dict[str, Any]]:
            nonlocal visit_list_cache
            if visit_list_cache is None:
                vl = svc.get_visit_list_for_asha(token_asha_id)
                visit_list_cache = {f"{item['member_id']}::{item['due_item']}": item for item in vl["items"]}
            return visit_list_cache

        with self._lock, self._connect() as conn:
            for op in operations:
                err_receipt, parsed = validate_batch_op_envelope(op, token_asha_id)
                if err_receipt is not None or parsed is None:
                    self._record_batch_receipt(err_receipt, counts, receipts)  # type: ignore[arg-type]
                    continue
                op_id, op_type, entity_key, payload = parsed
                dup_or_conflict = self._lookup_existing_operation(conn, op_id, op_type, entity_key)
                if dup_or_conflict is not None:
                    self._record_batch_receipt(dup_or_conflict, counts, receipts)
                    continue
                receipt = self._dispatch_operation(
                    conn,
                    svc,
                    get_asha_visit_keys,
                    token_asha_id,
                    op_id,
                    op_type,
                    entity_key,
                    payload,
                    hash_payload(payload),
                    server_time,
                )
                self._record_batch_receipt(receipt, counts, receipts)
            conn.commit()

        return {
            "server_time": server_time,
            "asha_id": token_asha_id,
            "total_received": len(operations),
            "accepted_count": counts["accepted"],
            "duplicate_count": counts["duplicate"],
            "conflict_count": counts["conflict"],
            "rejected_count": counts["rejected"],
            "receipts": receipts,
        }

    def list_verified_observations(
        self,
        asha_id: str,
        household_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Return verified OCR observations for an ASHA, optionally filtered by household."""
        clauses = ["asha_id = ?"]
        params: List[Any] = [asha_id]
        if household_id:
            clauses.append("household_id = ?")
            params.append(household_id.strip())
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM synced_verified_observations WHERE {' AND '.join(clauses)} ORDER BY verified_at DESC;",
                tuple(params),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_household_locations(self, asha_id: str) -> List[Dict[str, Any]]:
        """Return synced household GPS coordinates for an ASHA."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM synced_household_locations WHERE asha_id = ? ORDER BY household_id ASC;",
                (asha_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_route_plans(self, asha_id: str) -> List[Dict[str, Any]]:
        """Return synced route plans for an ASHA ordered newest-first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM synced_route_plans WHERE asha_id = ? ORDER BY created_at DESC;",
                (asha_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_followup_tasks(
        self,
        asha_id: str,
        household_id: Optional[str] = None,
        status: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Return synced follow-up tasks filtered by ASHA and optional household/status."""
        clauses = ["asha_id = ?"]
        params: List[Any] = [asha_id]
        if household_id:
            clauses.append("household_id = ?")
            params.append(household_id.strip())
        if status:
            clauses.append("status = ?")
            params.append(status.strip().upper())
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM synced_followup_tasks WHERE {' AND '.join(clauses)} "
                "ORDER BY due_date ASC, updated_at DESC;",
                tuple(params),
            ).fetchall()
        return [dict(r) for r in rows]

    def create_followup_task(
        self,
        svc: VisitDataService,
        asha_id: str,
        household_id: str,
        due_date: str,
        reason: str,
        title: Optional[str] = None,
        member_id: Optional[str] = None,
        source_record_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a follow-up task and matching TASK_CREATED care event."""
        hh = svc.get_household(household_id)
        if hh["household"]["asha_id"] != asha_id:
            raise SyncAuthError(f"Household '{household_id}' is not assigned to {asha_id}.")
        if member_id:
            mem = svc.get_member(member_id)
            if mem["member"]["household_id"] != household_id:
                raise ValueError(f"Member '{member_id}' does not belong to household '{household_id}'.")

        now = _utc_now_iso()
        task_id = f"FT-{household_id}-{int(time.time() * 1000)}-{secrets.token_hex(2)}"
        ev_id = f"CE-{task_id}-CREATE"
        op_id = f"OP-API-{task_id}"
        clean_title = (title or reason).strip()
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT INTO synced_followup_tasks (
                     task_id, operation_id, asha_id, household_id, member_id, source_record_id,
                     title, due_date, status, reason, rescheduled_date, reschedule_reason,
                     completed_at, actor_id, version, created_at, updated_at, recorded_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, NULL, NULL, NULL, ?, 1, ?, ?, ?);""",
                (
                    task_id,
                    op_id,
                    asha_id,
                    household_id,
                    member_id,
                    source_record_id,
                    clean_title,
                    due_date.strip(),
                    reason.strip(),
                    asha_id,
                    now,
                    now,
                    now,
                ),
            )
            conn.execute(
                """INSERT INTO synced_care_events (
                     event_id, operation_id, asha_id, household_id, member_id, event_type,
                     event_payload, occurred_at, created_at, actor_id, source_reference, recorded_at
                   ) VALUES (?, ?, ?, ?, ?, 'TASK_CREATED', ?, ?, ?, ?, ?, ?);""",
                (
                    ev_id,
                    op_id,
                    asha_id,
                    household_id,
                    member_id,
                    json.dumps({"task_id": task_id, "due_date": due_date.strip(), "reason": reason.strip()}),
                    now,
                    now,
                    asha_id,
                    task_id,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM synced_followup_tasks WHERE task_id = ?;", (task_id,)).fetchone()
        return dict(row)

    def transition_followup_task(
        self,
        asha_id: str,
        task_id: str,
        next_status: str,
        rescheduled_date: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Transition a follow-up task status and append an audit care event."""
        target = next_status.strip().upper()
        if target not in VALID_TASK_STATUSES:
            raise ValueError(f"Unsupported task status: '{next_status}'")

        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT * FROM synced_followup_tasks WHERE task_id = ?;", (task_id,)).fetchone()
            if existing is None:
                raise ResourceNotFoundError(f"Unknown task_id: '{task_id}'")
            if str(existing["asha_id"]) != asha_id:
                raise SyncAuthError(f"Task '{task_id}' does not belong to {asha_id}.")

            cur_status = str(existing["status"])
            if cur_status == "COMPLETED":
                raise ValueError(f"Completed task '{task_id}' cannot transition to '{target}'.")
            if target not in ALLOWED_TASK_TRANSITIONS.get(cur_status, set()):
                raise ValueError(f"Invalid task transition: {cur_status} -> {target}.")
            if target == "RESCHEDULED" and not (rescheduled_date and rescheduled_date.strip()):
                raise ValueError("rescheduled_date is required when rescheduling a task.")

            new_version = int(existing["version"]) + 1
            new_resched = rescheduled_date.strip() if target == "RESCHEDULED" else existing["rescheduled_date"]
            new_due = new_resched if target == "RESCHEDULED" and new_resched else existing["due_date"]
            new_completed = now if target == "COMPLETED" else existing["completed_at"]
            new_r_reason = reason.strip() if reason and target == "RESCHEDULED" else existing["reschedule_reason"]

            conn.execute(
                """UPDATE synced_followup_tasks
                   SET status = ?, due_date = ?, rescheduled_date = ?, reschedule_reason = ?,
                       completed_at = ?, updated_at = ?, version = ?, recorded_at = ?
                   WHERE task_id = ?;""",
                (target, new_due, new_resched, new_r_reason, new_completed, now, new_version, now, task_id),
            )
            ev_id = f"CE-{task_id}-V{new_version}"
            ev_type = (
                "TASK_COMPLETED"
                if target == "COMPLETED"
                else "TASK_RESCHEDULED"
                if target == "RESCHEDULED"
                else f"TASK_{target}"
            )
            conn.execute(
                """INSERT INTO synced_care_events (
                     event_id, operation_id, asha_id, household_id, member_id, event_type,
                     event_payload, occurred_at, created_at, actor_id, source_reference, recorded_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);""",
                (
                    ev_id,
                    f"OP-API-{ev_id}",
                    asha_id,
                    existing["household_id"],
                    existing["member_id"],
                    ev_type,
                    json.dumps(
                        {"task_id": task_id, "from": cur_status, "to": target, "due_date": new_due, "reason": reason}
                    ),
                    now,
                    now,
                    asha_id,
                    task_id,
                    now,
                ),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM synced_followup_tasks WHERE task_id = ?;", (task_id,)).fetchone()
        return dict(updated)

    def get_timeline(
        self,
        svc: VisitDataService,
        asha_id: str,
        household_id: str,
        member_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Assemble chronological register milestones, care events, and notes for a household."""
        hh = svc.get_household(household_id)
        if hh["household"]["asha_id"] != asha_id:
            raise SyncAuthError(f"Household '{household_id}' is not assigned to {asha_id}.")

        entries: List[Dict[str, Any]] = []
        target_member_ids = [member_id] if member_id else [m["member_id"] for m in hh["members"]]
        for mid in target_member_ids:
            m = svc.get_member(mid)["member"]
            if m["household_id"] != household_id:
                raise ValueError(f"Member '{mid}' does not belong to household '{household_id}'.")
            if m.get("lmp_date"):
                entries.append(
                    {
                        "id": f"REG-{mid}-LMP",
                        "source_kind": "register_milestone",
                        "event_type": "PREGNANCY_LMP",
                        "title": f"LMP recorded for {m['name']}",
                        "occurred_at": f"{m['lmp_date']}T00:00:00Z",
                        "household_id": household_id,
                        "member_id": mid,
                        "actor_id": m["asha_id"],
                        "sync_status": "synced",
                        "source_reference": mid,
                        "details": {"date": m["lmp_date"]},
                    }
                )
            for dose_code, dt in (m.get("td_doses") or {}).items():
                if dt:
                    entries.append(
                        {
                            "id": f"REG-{mid}-TD-{dose_code}",
                            "source_kind": "register_milestone",
                            "event_type": "TD_DOSE_RECORDED",
                            "title": f"{dose_code} administered ({m['name']})",
                            "occurred_at": f"{dt}T00:00:00Z",
                            "household_id": household_id,
                            "member_id": mid,
                            "actor_id": m["asha_id"],
                            "sync_status": "synced",
                            "source_reference": f"{mid}::{dose_code}",
                            "details": {"code": dose_code, "date": dt},
                        }
                    )
            for v_code, dt in (m.get("child_vaccines") or {}).items():
                if dt:
                    entries.append(
                        {
                            "id": f"REG-{mid}-VAX-{v_code}",
                            "source_kind": "register_milestone",
                            "event_type": "VACCINE_RECORDED",
                            "title": f"{v_code} given ({m['name']})",
                            "occurred_at": f"{dt}T00:00:00Z",
                            "household_id": household_id,
                            "member_id": mid,
                            "actor_id": m["asha_id"],
                            "sync_status": "synced",
                            "source_reference": f"{mid}::{v_code}",
                            "details": {"code": v_code, "date": dt},
                        }
                    )

        with self._connect() as conn:
            ev_rows = conn.execute(
                "SELECT * FROM synced_care_events WHERE asha_id = ? AND household_id = ?;",
                (asha_id, household_id),
            ).fetchall()
            for r in ev_rows:
                if member_id and r["member_id"] != member_id:
                    continue
                entries.append(
                    {
                        "id": r["event_id"],
                        "source_kind": "care_event",
                        "event_type": r["event_type"],
                        "title": f"{str(r['event_type']).replace('_', ' ').title()}",
                        "occurred_at": r["occurred_at"],
                        "household_id": r["household_id"],
                        "member_id": r["member_id"],
                        "actor_id": r["actor_id"],
                        "sync_status": "synced",
                        "source_reference": r["source_reference"],
                        "details": json.loads(r["event_payload"]) if r["event_payload"] else {},
                    }
                )

            note_rows = conn.execute(
                "SELECT * FROM synced_followup_notes WHERE asha_id = ? AND household_id = ?;",
                (asha_id, household_id),
            ).fetchall()
            seen_refs = {e.get("source_reference") for e in entries if e["source_kind"] == "care_event"}
            for nr in note_rows:
                if member_id and nr["member_id"] != member_id:
                    continue
                if nr["note_id"] in seen_refs:
                    continue
                entries.append(
                    {
                        "id": f"SYNC-NOTE-{nr['note_id']}",
                        "source_kind": "care_event",
                        "event_type": "FOLLOWUP_NOTE_ADDED",
                        "title": "Follow-up note recorded",
                        "occurred_at": nr["created_at"],
                        "household_id": nr["household_id"],
                        "member_id": nr["member_id"],
                        "actor_id": nr["asha_id"],
                        "sync_status": "synced",
                        "source_reference": nr["note_id"],
                        "details": {"note_text": nr["note_text"], "note_language": nr["note_language"]},
                    }
                )

        entries.sort(key=lambda e: str(e.get("occurred_at", "")), reverse=True)
        return entries

    def get_asha_sync_summary(self, asha_id: str) -> Dict[str, Any]:
        """Return per-table synced record counts for an ASHA."""
        with self._connect() as conn:
            ops = conn.execute("SELECT COUNT(*) FROM synced_operations WHERE asha_id = ?;", (asha_id,)).fetchone()[0]
            vc = conn.execute(
                "SELECT COUNT(*) FROM synced_visit_completions WHERE asha_id = ?;", (asha_id,)
            ).fetchone()[0]
            alt = conn.execute(
                "SELECT COUNT(*) FROM synced_alert_acknowledgements WHERE asha_id = ?;", (asha_id,)
            ).fetchone()[0]
            fn = conn.execute("SELECT COUNT(*) FROM synced_followup_notes WHERE asha_id = ?;", (asha_id,)).fetchone()[0]
            ft = conn.execute("SELECT COUNT(*) FROM synced_followup_tasks WHERE asha_id = ?;", (asha_id,)).fetchone()[0]
            ce = conn.execute("SELECT COUNT(*) FROM synced_care_events WHERE asha_id = ?;", (asha_id,)).fetchone()[0]
        return {
            "asha_id": asha_id,
            "operations_count": int(ops),
            "visit_completions_count": int(vc),
            "alert_acknowledgements_count": int(alt),
            "followup_notes_count": int(fn),
            "followup_tasks_count": int(ft),
            "care_events_count": int(ce),
        }
