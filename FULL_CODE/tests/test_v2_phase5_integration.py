"""End-to-end backend sync integration tests for MedShield V2 Phase 5 (Phases 1-4 combined)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api import visit_routes
from api.data_app import create_app
from api.sync_store import ServerSyncStore
from config import DATA_DIR, VIS_PROTOCOL_PATH
from data_engine.service import VisitDataService


def test_phase5_cross_feature_combined_sync_idempotency_and_conflicts(tmp_path):
    required = (
        VIS_PROTOCOL_PATH,
        DATA_DIR / "ashas.csv",
        DATA_DIR / "households.csv",
        DATA_DIR / "household_register.csv",
    )
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        pytest.skip(f"Requires local data/ files not tracked in git: {', '.join(missing)}")
    store = ServerSyncStore(db_path=tmp_path / "sync_p5.sqlite", secret="phase5-test-secret")
    svc = VisitDataService()
    ashas = svc.list_ashas()
    a1 = ashas[0]["asha_id"]
    a1_name = ashas[0]["asha_name"]
    a2 = ashas[1]["asha_id"]
    a2_name = ashas[1]["asha_name"]

    a1_visits = svc.get_visit_list_for_asha(a1)["items"]
    hh1 = a1_visits[0]["household_id"]
    mem1 = a1_visits[0]["member_id"]
    due1 = a1_visits[0]["due_item"]

    app = create_app()
    orig_store = visit_routes.get_sync_store
    visit_routes.get_sync_store = lambda: store  # type: ignore[assignment]
    try:
        client = TestClient(app)
        tok1 = client.post(
            "/v1/data/sync/token",
            json={"asha_id": a1, "asha_name": a1_name},
        ).json()["access_token"]
        tok2 = client.post(
            "/v1/data/sync/token",
            json={"asha_id": a2, "asha_name": a2_name},
        ).json()["access_token"]

        visit_key = f"{mem1}::{due1}"
        combined_ops = [
            {
                "operation_id": "OP-P5-VC-1",
                "operation_type": "visit_completion",
                "entity_key": visit_key,
                "asha_id": a1,
                "created_at": "2026-10-26T09:00:00Z",
                "payload": {
                    "completion_id": "VC-P5-1",
                    "visit_key": visit_key,
                    "member_id": mem1,
                    "due_item": due1,
                    "asha_id": a1,
                    "completed_at": "2026-10-26T09:00:00Z",
                    "notes": "Completed home visit check",
                },
            },
            {
                "operation_id": "OP-P5-DOC-1",
                "operation_type": "document_verification_audit",
                "entity_key": "VO-P5-1",
                "asha_id": a1,
                "created_at": "2026-10-26T09:05:00Z",
                "payload": {
                    "observation_id": "VO-P5-1",
                    "document_id": "DOC-P5-1",
                    "household_id": hh1,
                    "member_id": mem1,
                    "asha_id": a1,
                    "image_sha256": "deadbeef1234",
                    "field_key": "bp_reading",
                    "field_label": "Blood Pressure",
                    "extracted_raw_value": "148/96",
                    "verified_value": "146/94",
                    "unit": "mmHg",
                    "verification_status": "CORRECTED",
                    "verified_by": a1,
                    "verified_at": "2026-10-26T09:05:00Z",
                },
            },
            {
                "operation_id": "OP-P5-FT-1",
                "operation_type": "followup_task_upsert",
                "entity_key": "FT-P5-1",
                "asha_id": a1,
                "created_at": "2026-10-26T09:06:00Z",
                "payload": {
                    "task_id": "FT-P5-1",
                    "household_id": hh1,
                    "member_id": mem1,
                    "asha_id": a1,
                    "source_record_id": "VO-P5-1",
                    "title": "Follow-up Blood Pressure: 146/94 mmHg",
                    "due_date": "2026-10-29",
                    "status": "PENDING",
                    "reason": "From verified OCR observation VO-P5-1",
                    "version": 1,
                    "created_at": "2026-10-26T09:06:00Z",
                    "updated_at": "2026-10-26T09:06:00Z",
                },
            },
            {
                "operation_id": "OP-P5-CE-1",
                "operation_type": "care_event_record",
                "entity_key": "CE-P5-1",
                "asha_id": a1,
                "created_at": "2026-10-26T09:06:00Z",
                "payload": {
                    "event_id": "CE-P5-1",
                    "household_id": hh1,
                    "member_id": mem1,
                    "event_type": "TASK_CREATED",
                    "event_payload": {"task_id": "FT-P5-1"},
                    "occurred_at": "2026-10-26T09:06:00Z",
                    "actor_id": a1,
                    "source_reference": "VO-P5-1",
                },
            },
            {
                "operation_id": "OP-P5-LOC-1",
                "operation_type": "household_location_upsert",
                "entity_key": hh1,
                "asha_id": a1,
                "created_at": "2026-10-26T09:10:00Z",
                "payload": {
                    "household_id": hh1,
                    "asha_id": a1,
                    "latitude": 25.4358,
                    "longitude": 81.8463,
                    "accuracy_m": 9.0,
                    "captured_at": "2026-10-26T09:09:00Z",
                    "capture_source": "device_gps",
                    "verification_status": "VERIFIED",
                    "captured_by": a1,
                    "verified_by": a1,
                    "verified_at": "2026-10-26T09:10:00Z",
                    "version": 2,
                    "updated_at": "2026-10-26T09:10:00Z",
                },
            },
            {
                "operation_id": "OP-P5-GG-1",
                "operation_type": "geo_group_upsert",
                "entity_key": "GG-P5-1",
                "asha_id": a1,
                "created_at": "2026-10-26T09:11:00Z",
                "payload": {
                    "group_id": "GG-P5-1",
                    "asha_id": a1,
                    "name": "East Hamlet",
                    "radius_km": 1.0,
                    "is_manual": False,
                    "member_household_ids": [hh1],
                    "centroid_lat": 25.4358,
                    "centroid_lng": 81.8463,
                    "version": 1,
                    "created_at": "2026-10-26T09:11:00Z",
                    "updated_at": "2026-10-26T09:11:00Z",
                },
            },
            {
                "operation_id": "OP-P5-RTE-1",
                "operation_type": "route_plan_upsert",
                "entity_key": "RT-P5-1",
                "asha_id": a1,
                "created_at": "2026-10-26T09:12:00Z",
                "payload": {
                    "route_id": "RT-P5-1",
                    "asha_id": a1,
                    "plan_date": "2026-10-26",
                    "name": "Integrated Morning Route",
                    "total_straight_line_km": 0.42,
                    "status": "ACTIVE",
                    "stops": [
                        {
                            "household_id": hh1,
                            "stop_order": 1,
                            "visit_status": "VISITED",
                        }
                    ],
                    "version": 1,
                    "created_at": "2026-10-26T09:12:00Z",
                    "updated_at": "2026-10-26T09:12:00Z",
                },
            },
        ]

        r1 = client.post(
            "/v1/data/sync",
            json={"operations": combined_ops},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["accepted_count"] == len(combined_ops)
        assert d1["conflict_count"] == 0
        assert d1["rejected_count"] == 0

        # Idempotent retry of same batch -> duplicate_count == len(combined_ops), 0 new inserts
        r_dup = client.post(
            "/v1/data/sync",
            json={"operations": combined_ops},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_dup.status_code == 200
        d_dup = r_dup.json()
        assert d_dup["accepted_count"] == 0
        assert d_dup["duplicate_count"] == len(combined_ops)

        # Stale version conflict check on household_location_upsert (server holds v2 -> v1 must conflict)
        stale_loc = {
            "operation_id": "OP-P5-LOC-STALE",
            "operation_type": "household_location_upsert",
            "entity_key": hh1,
            "asha_id": a1,
            "created_at": "2026-10-26T09:20:00Z",
            "payload": {
                "household_id": hh1,
                "asha_id": a1,
                "latitude": 25.43,
                "longitude": 81.84,
                "accuracy_m": 15.0,
                "captured_at": "2026-10-26T09:01:00Z",
                "capture_source": "device_gps",
                "verification_status": "UNVERIFIED",
                "version": 1,
                "updated_at": "2026-10-26T09:01:00Z",
            },
        }
        # Cross-ASHA access attempt on hh1 denied / rejected cleanly
        cross_asha_op = {
            "operation_id": "OP-P5-CROSS",
            "operation_type": "household_location_upsert",
            "entity_key": hh1,
            "asha_id": a2,
            "created_at": "2026-10-26T09:21:00Z",
            "payload": {
                "household_id": hh1,
                "asha_id": a2,
                "latitude": 25.44,
                "longitude": 81.85,
                "accuracy_m": 10.0,
                "captured_at": "2026-10-26T09:21:00Z",
                "capture_source": "device_gps",
                "verification_status": "UNVERIFIED",
                "version": 3,
                "updated_at": "2026-10-26T09:21:00Z",
            },
        }

        r_stale = client.post(
            "/v1/data/sync",
            json={"operations": [stale_loc]},
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r_stale.status_code == 200
        assert r_stale.json()["conflict_count"] == 1

        r_cross = client.post(
            "/v1/data/sync",
            json={"operations": [cross_asha_op]},
            headers={"Authorization": f"Bearer {tok2}"},
        )
        assert r_cross.status_code == 200
        assert r_cross.json()["rejected_count"] == 1
    finally:
        visit_routes.get_sync_store = orig_store  # type: ignore[assignment]
