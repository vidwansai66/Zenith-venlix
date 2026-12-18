"""Python tests for MedShield V2 Phase 4: Household Location, Geo Group & Route Plan Sync."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api import visit_routes
from api.data_app import create_app
from api.sync_store import ServerSyncStore
from config import DATA_DIR, VIS_PROTOCOL_PATH
from data_engine.service import VisitDataService


def test_phase4_geo_location_group_route_sync_idempotency_and_conflicts(tmp_path):
    required = (
        VIS_PROTOCOL_PATH,
        DATA_DIR / "ashas.csv",
        DATA_DIR / "households.csv",
        DATA_DIR / "household_register.csv",
    )
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        pytest.skip(f"Requires local data/ files not tracked in git: {', '.join(missing)}")
    store = ServerSyncStore(db_path=tmp_path / "sync_p4.sqlite", secret="phase4-test-secret")
    svc = VisitDataService()
    ashas = svc.list_ashas()
    a1 = ashas[0]["asha_id"]
    a1_name = ashas[0]["asha_name"]
    a2 = ashas[1]["asha_id"]
    a2_name = ashas[1]["asha_name"]
    hh1 = svc.get_visit_list_for_asha(a1)["items"][0]["household_id"]

    app = create_app()
    orig_store = visit_routes.get_sync_store
    visit_routes.get_sync_store = lambda: store  # type: ignore[assignment]
    try:
        client = TestClient(app)
        tok1 = client.post("/v1/data/sync/token", json={"asha_id": a1, "asha_name": a1_name}).json()["access_token"]
        client.post("/v1/data/sync/token", json={"asha_id": a2, "asha_name": a2_name}).raise_for_status()

        # 1. Valid location + geo group + route plan accepted
        batch1 = {
            "operations": [
                {
                    "operation_id": "OP-LOC-1",
                    "operation_type": "household_location_upsert",
                    "entity_key": hh1,
                    "asha_id": a1,
                    "created_at": "2026-10-26T10:00:00Z",
                    "payload": {
                        "household_id": hh1,
                        "asha_id": a1,
                        "latitude": 25.4358,
                        "longitude": 81.8463,
                        "accuracy_m": 8.5,
                        "captured_at": "2026-10-26T09:59:00Z",
                        "capture_source": "device_gps",
                        "verification_status": "VERIFIED",
                        "captured_by": a1,
                        "verified_by": a1,
                        "verified_at": "2026-10-26T10:00:00Z",
                        "version": 2,
                        "updated_at": "2026-10-26T10:00:00Z",
                    },
                },
                {
                    "operation_id": "OP-GRP-1",
                    "operation_type": "geo_group_upsert",
                    "entity_key": "GG-1",
                    "asha_id": a1,
                    "created_at": "2026-10-26T10:01:00Z",
                    "payload": {
                        "group_id": "GG-1",
                        "asha_id": a1,
                        "name": "Cluster 1",
                        "radius_km": 1.0,
                        "is_manual": False,
                        "member_household_ids": [hh1],
                        "centroid_lat": 25.4358,
                        "centroid_lng": 81.8463,
                        "version": 1,
                        "created_at": "2026-10-26T10:01:00Z",
                        "updated_at": "2026-10-26T10:01:00Z",
                    },
                },
                {
                    "operation_id": "OP-RTE-1",
                    "operation_type": "route_plan_upsert",
                    "entity_key": "RT-1",
                    "asha_id": a1,
                    "created_at": "2026-10-26T10:02:00Z",
                    "payload": {
                        "route_id": "RT-1",
                        "asha_id": a1,
                        "plan_date": "2026-10-26",
                        "name": "Morning Route",
                        "total_straight_line_km": 1.25,
                        "status": "ACTIVE",
                        "stops": [{"household_id": hh1, "stop_order": 1}],
                        "version": 1,
                        "created_at": "2026-10-26T10:02:00Z",
                        "updated_at": "2026-10-26T10:02:00Z",
                    },
                },
            ]
        }
        r1 = client.post("/v1/data/sync", json=batch1, headers={"Authorization": f"Bearer {tok1}"})
        assert r1.status_code == 200
        assert r1.json()["accepted_count"] == 3

        # 2. Idempotent replay returns duplicate_count == 3
        r2 = client.post("/v1/data/sync", json=batch1, headers={"Authorization": f"Bearer {tok1}"})
        assert r2.status_code == 200
        assert r2.json()["duplicate_count"] == 3

        # 3. Stale version triggers conflict rather than silent overwrite
        stale_res = client.post(
            "/v1/data/sync",
            json={
                "operations": [
                    {
                        "operation_id": "OP-LOC-STALE",
                        "operation_type": "household_location_upsert",
                        "entity_key": hh1,
                        "asha_id": a1,
                        "created_at": "2026-10-26T09:50:00Z",
                        "payload": {
                            "household_id": hh1,
                            "asha_id": a1,
                            "latitude": 25.44,
                            "longitude": 81.85,
                            "verification_status": "UNVERIFIED",
                            "version": 1,
                            "updated_at": "2026-10-26T09:50:00Z",
                        },
                    }
                ]
            },
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert stale_res.status_code == 200
        assert stale_res.json()["conflict_count"] == 1

        # 4. Null Island (0, 0) & cross-ASHA update rejected
        bad_coords = client.post(
            "/v1/data/sync",
            json={
                "operations": [
                    {
                        "operation_id": "OP-LOC-ZERO",
                        "operation_type": "household_location_upsert",
                        "entity_key": hh1,
                        "asha_id": a1,
                        "created_at": "2026-10-26T10:05:00Z",
                        "payload": {
                            "household_id": hh1,
                            "asha_id": a1,
                            "latitude": 0.0,
                            "longitude": 0.0,
                            "verification_status": "VERIFIED",
                            "version": 3,
                            "updated_at": "2026-10-26T10:05:00Z",
                        },
                    },
                    {
                        "operation_id": "OP-LOC-UNAUTH",
                        "operation_type": "household_location_upsert",
                        "entity_key": hh1,
                        "asha_id": a2,
                        "created_at": "2026-10-26T10:06:00Z",
                        "payload": {
                            "household_id": hh1,
                            "asha_id": a2,
                            "latitude": 25.5,
                            "longitude": 81.9,
                            "verification_status": "VERIFIED",
                            "version": 3,
                            "updated_at": "2026-10-26T10:06:00Z",
                        },
                    },
                ]
            },
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert bad_coords.status_code == 200
        assert bad_coords.json()["rejected_count"] == 2

        # 5. Read synced locations & routes
        locs_out = client.get("/v1/data/geo/locations", headers={"Authorization": f"Bearer {tok1}"}).json()
        assert locs_out["total"] == 1
        assert locs_out["locations"][0]["household_id"] == hh1
        routes_out = client.get("/v1/data/geo/routes", headers={"Authorization": f"Bearer {tok1}"}).json()
        assert routes_out["total"] == 1
        assert routes_out["routes"][0]["route_id"] == "RT-1"
    finally:
        visit_routes.get_sync_store = orig_store
