"""Python tests for MedShield V2 Phase 1: Explainable Prioritization, Data-Quality Flags & Timelines."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api import visit_routes
from api.data_app import create_app
from api.sync_store import ServerSyncStore
from config import DATA_DIR, VIS_PROTOCOL_PATH
from data_engine.cleaner import clean_register
from data_engine.loader import parse_dated_code_list, parse_semicolon_list
from data_engine.prioritization_explain import (
    VIS_RULE_APPROVAL_STATUS,
    VIS_RULE_VERSION,
    extract_member_data_quality_flags,
)
from data_engine.service import VisitDataService


def _require_visit_data() -> None:
    required = (
        VIS_PROTOCOL_PATH,
        DATA_DIR / "ashas.csv",
        DATA_DIR / "households.csv",
        DATA_DIR / "household_register.csv",
    )
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        pytest.skip(f"Requires local data/ files not tracked in git: {', '.join(missing)}")


def _pick_asha_fixture():
    _require_visit_data()
    svc = VisitDataService()
    ashas = svc.list_ashas()
    a1 = ashas[0]["asha_id"]
    a1_name = ashas[0]["asha_name"]
    a2 = ashas[1]["asha_id"]
    vl1 = svc.get_visit_list_for_asha(a1)
    return svc, (a1, a1_name, vl1["items"][0]), a2


def test_python_explanations_and_data_quality_flags_preserve_v1_contract():
    svc, (a1, _a1_name, item), _a2 = _pick_asha_fixture()

    assert "explanation" in item
    exp = item["explanation"]
    assert exp["rule_id"] == item["rule_id"]
    assert exp["rule_version"] == VIS_RULE_VERSION
    assert exp["rule_approval_status"] == "UNAPPROVED_DRAFT"
    assert VIS_RULE_APPROVAL_STATUS == "UNAPPROVED_DRAFT"
    assert exp["requires_human_review"] is True
    assert item["source_section"] in exp["protocol_section_ids"]
    assert exp["source_record_ids"]["member_id"] == item["member_id"]

    mem_detail = svc.get_member(item["member_id"])
    assert isinstance(mem_detail["member"]["data_quality_flags"], list)

    # Synthetic anomaly flags extraction preserves raw anomalies without altering clinical danger
    import pandas as pd

    anomaly_df = pd.DataFrame(
        [
            {
                "member_id": "M-PY-ANOM",
                "household_id": "HH-1",
                "village": "Amrapur",
                "asha_id": a1,
                "name": "Test Row",
                "relation": "Head",
                "sex": "M",
                "dob": "2027-02-01",
                "pregnant": "Y",
                "lmp_date": "",
                "edd": "2026-08-01",
                "anc_visit_dates": "",
                "last_anc_bp": "0/0",
                "last_hb_gdl": "",
                "td_booster_eligible": "",
                "td_doses": "Td-1:bad-date",
                "place_of_delivery": "",
                "birth_weight_kg": "",
                "hbnc_visits_done": "",
                "child_vaccines": "BCG:2026-01-01;bcg:2026-01-02;OPV-1",
                "last_muac_cm": "",
                "last_muac_date": "",
                "bilateral_pitting_oedema": "",
                "ncd_condition": "DM",
                "last_bp_check_date": "",
                "last_bp_reading": "",
                "last_sugar_check_date": "",
                "last_rbs_mg_dl": "",
            }
        ]
    )
    anomaly_df["anc_visit_date_list"] = anomaly_df["anc_visit_dates"].map(parse_semicolon_list)
    anomaly_df["hbnc_visit_list"] = anomaly_df["hbnc_visits_done"].map(parse_semicolon_list)
    anomaly_df["td_dose_entries"] = anomaly_df["td_doses"].map(parse_dated_code_list)
    anomaly_df["child_vaccine_entries"] = anomaly_df["child_vaccines"].map(parse_dated_code_list)
    cleaned_df, audit = clean_register(anomaly_df)
    row = cleaned_df.iloc[0]
    ev_dicts = [
        {
            "member_id": e.member_id,
            "column": e.column,
            "category": e.category,
            "action": e.action,
            "raw_value": e.raw_value,
            "cleaned_value": e.cleaned_value,
            "details": e.details,
        }
        for e in audit.events
    ]
    flags = extract_member_data_quality_flags(row, ev_dicts, "2026-10-26")
    ftypes = {f["flag_type"] for f in flags}
    assert {
        "MISSING_REQUIRED_DATE",
        "INVALID_DATE",
        "CONFLICTING_RECORD",
        "DUPLICATE_OPERATIONAL_RECORD",
        "UNVERIFIED_VALUE",
    } <= ftypes


def test_v2_sync_followup_tasks_care_events_and_timelines(tmp_path, monkeypatch):
    svc, (a1, a1_name, v1), a2 = _pick_asha_fixture()
    store = ServerSyncStore(db_path=tmp_path / "sync_v2.sqlite", secret="test-v2-secret")
    monkeypatch.setattr(visit_routes, "get_service", lambda: svc)
    monkeypatch.setattr(visit_routes, "get_sync_store", lambda: store)

    client = TestClient(create_app())
    tok = client.post("/v1/data/sync/token", json={"asha_id": a1, "asha_name": a1_name}).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # 1. API followup-task create -> reschedule -> complete -> reject invalid transition
    create_res = client.post(
        "/v1/data/followup-tasks",
        headers=headers,
        json={
            "household_id": v1["household_id"],
            "member_id": v1["member_id"],
            "due_date": "2026-10-28",
            "reason": "Re-check maternal BP",
            "title": "Maternal BP Re-check",
        },
    )
    assert create_res.status_code == 200
    task = create_res.json()
    assert task["status"] == "PENDING"
    task_id = task["task_id"]

    resched_res = client.post(
        f"/v1/data/followup-tasks/{task_id}/reschedule",
        headers=headers,
        json={"rescheduled_date": "2026-10-30", "reason": "Beneficiary unavailable"},
    )
    assert resched_res.status_code == 200
    assert resched_res.json()["status"] == "RESCHEDULED"
    assert resched_res.json()["version"] == 2

    comp_res = client.post(f"/v1/data/followup-tasks/{task_id}/complete", headers=headers)
    assert comp_res.status_code == 200
    assert comp_res.json()["status"] == "COMPLETED"
    assert comp_res.json()["version"] == 3

    bad_resched = client.post(
        f"/v1/data/followup-tasks/{task_id}/reschedule",
        headers=headers,
        json={"rescheduled_date": "2026-11-02"},
    )
    assert bad_resched.status_code == 400

    # 2. Offline sync batch with followup_task_upsert + care_event_record + conflict check + idempotency
    sync_batch = {
        "operations": [
            {
                "operation_id": "OP-FT-SYNC-1",
                "operation_type": "followup_task_upsert",
                "entity_key": "FT-OFFLINE-1",
                "asha_id": a1,
                "payload": {
                    "task_id": "FT-OFFLINE-1",
                    "household_id": v1["household_id"],
                    "member_id": v1["member_id"],
                    "asha_id": a1,
                    "title": "Offline Follow-up",
                    "due_date": "2026-10-29",
                    "status": "PENDING",
                    "reason": "Post-visit recheck",
                    "version": 1,
                    "updated_at": "2026-10-26T10:00:00Z",
                },
            },
            {
                "operation_id": "OP-CE-SYNC-1",
                "operation_type": "care_event_record",
                "entity_key": "CE-OFFLINE-1",
                "asha_id": a1,
                "payload": {
                    "event_id": "CE-OFFLINE-1",
                    "household_id": v1["household_id"],
                    "member_id": v1["member_id"],
                    "event_type": "COUNSELING_DONE",
                    "event_payload": {"topic": "ORS"},
                    "occurred_at": "2026-10-26T10:05:00Z",
                },
            },
            {
                "operation_id": "OP-FT-UNAUTH",
                "operation_type": "followup_task_upsert",
                "entity_key": "FT-FORGED",
                "asha_id": a2,
                "payload": {
                    "task_id": "FT-FORGED",
                    "household_id": v1["household_id"],
                    "due_date": "2026-10-27",
                    "status": "PENDING",
                    "reason": "X",
                    "version": 1,
                },
            },
        ]
    }
    sync_r1 = client.post("/v1/data/sync", headers=headers, json=sync_batch)
    assert sync_r1.status_code == 200
    d1 = sync_r1.json()
    assert d1["accepted_count"] == 2
    assert d1["rejected_count"] == 1

    # Idempotent retry
    sync_r2 = client.post("/v1/data/sync", headers=headers, json=sync_batch)
    assert sync_r2.status_code == 200
    assert sync_r2.json()["duplicate_count"] == 2

    # Version conflict: trying to downgrade completed server task
    conflict_res = client.post(
        "/v1/data/sync",
        headers=headers,
        json={
            "operations": [
                {
                    "operation_id": "OP-FT-STALE",
                    "operation_type": "followup_task_upsert",
                    "entity_key": task_id,
                    "asha_id": a1,
                    "payload": {
                        "task_id": task_id,
                        "household_id": v1["household_id"],
                        "member_id": v1["member_id"],
                        "asha_id": a1,
                        "title": "Stale Overwrite",
                        "due_date": "2026-10-28",
                        "status": "PENDING",
                        "reason": "Stale client",
                        "version": 1,
                        "updated_at": "2026-10-26T00:00:00Z",
                    },
                }
            ]
        },
    )
    assert conflict_res.status_code == 200
    assert conflict_res.json()["conflict_count"] == 1

    # 3. Timeline endpoints
    hh_tl = client.get(f"/v1/data/households/{v1['household_id']}/timeline", headers=headers)
    assert hh_tl.status_code == 200
    assert hh_tl.json()["total"] >= 3
    mem_tl = client.get(f"/v1/data/members/{v1['member_id']}/timeline", headers=headers)
    assert mem_tl.status_code == 200
    assert any(e["event_type"] == "TASK_COMPLETED" for e in mem_tl.json()["events"])
