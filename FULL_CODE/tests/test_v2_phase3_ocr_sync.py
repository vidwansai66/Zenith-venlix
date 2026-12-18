"""Python tests for MedShield V2 Phase 3: Verified OCR Observation Sync & Human Verification Enforcement."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api import visit_routes
from api.data_app import create_app
from api.sync_store import ServerSyncStore
from config import DATA_DIR, VIS_PROTOCOL_PATH
from data_engine.service import VisitDataService


def test_sync_accepts_human_verified_observations_idempotently_and_rejects_unverified(
    tmp_path,
):
    required = (
        VIS_PROTOCOL_PATH,
        DATA_DIR / "ashas.csv",
        DATA_DIR / "households.csv",
        DATA_DIR / "household_register.csv",
    )
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        pytest.skip(f"Requires local data/ files not tracked in git: {', '.join(missing)}")
    store = ServerSyncStore(db_path=tmp_path / "sync_p3.sqlite", secret="phase3-test-secret")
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
        tok1 = client.post(
            "/v1/data/sync/token",
            json={"asha_id": a1, "asha_name": a1_name},
        ).json()["access_token"]
        tok2 = client.post(
            "/v1/data/sync/token",
            json={"asha_id": a2, "asha_name": a2_name},
        ).json()["access_token"]

        # 1. Valid human-verified & corrected observations sync cleanly
        batch_payload = {
            "operations": [
                {
                    "operation_id": "OP-DOC-P3-1",
                    "operation_type": "document_verification_audit",
                    "entity_key": "VO-P3-1",
                    "asha_id": a1,
                    "created_at": "2026-10-26T10:00:00Z",
                    "payload": {
                        "observation_id": "VO-P3-1",
                        "document_id": "DOC-1",
                        "household_id": hh1,
                        "member_id": None,
                        "asha_id": a1,
                        "image_sha256": "deadbeef1234",
                        "field_key": "blood_pressure",
                        "field_label": "Blood Pressure (BP)",
                        "extracted_raw_value": "140/90",
                        "verified_value": "142/92",
                        "unit": "mmHg",
                        "verification_status": "CORRECTED",
                        "ocr_confidence": 0.67,
                        "source_line_ref": "L2",
                        "verified_by": a1,
                        "verified_at": "2026-10-26T10:05:00Z",
                    },
                }
            ]
        }
        r1 = client.post(
            "/v1/data/sync",
            json=batch_payload,
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["accepted_count"] == 1
        assert body1["receipts"][0]["status"] == "accepted"

        # 2. Idempotent duplicate retry returns duplicate without duplicating rows
        r2 = client.post(
            "/v1/data/sync",
            json=batch_payload,
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r2.status_code == 200
        assert r2.json()["duplicate_count"] == 1

        # 3. Unverified OCR extraction must be REJECTED by server gate
        r3 = client.post(
            "/v1/data/sync",
            json={
                "operations": [
                    {
                        "operation_id": "OP-DOC-UNVERIFIED",
                        "operation_type": "document_verification_audit",
                        "entity_key": "VO-UNVERIFIED",
                        "asha_id": a1,
                        "created_at": "2026-10-26T10:06:00Z",
                        "payload": {
                            "observation_id": "VO-UNVERIFIED",
                            "document_id": "DOC-2",
                            "household_id": hh1,
                            "asha_id": a1,
                            "field_key": "haemoglobin_gdl",
                            "field_label": "Haemoglobin (Hb)",
                            "verified_value": "8.4",
                            "verification_status": "UNVERIFIED",
                        },
                    }
                ]
            },
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert r3.status_code == 200
        assert r3.json()["rejected_count"] == 1
        assert "Human verification required" in r3.json()["receipts"][0]["detail"]

        # 4. Authorized household observation listing returns synced item; unauthorized ASHA gets 403
        list_ok = client.get(
            f"/v1/data/households/{hh1}/verified-observations",
            headers={"Authorization": f"Bearer {tok1}"},
        )
        assert list_ok.status_code == 200
        obs_list = list_ok.json()["observations"]
        assert len(obs_list) == 1
        assert obs_list[0]["verified_value"] == "142/92"
        assert obs_list[0]["verification_status"] == "CORRECTED"

        list_forbidden = client.get(
            f"/v1/data/households/{hh1}/verified-observations",
            headers={"Authorization": f"Bearer {tok2}"},
        )
        assert list_forbidden.status_code == 403
    finally:
        visit_routes.get_sync_store = orig_store
