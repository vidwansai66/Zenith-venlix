"""Phase 6 tests: production CSV generation, FastAPI data endpoints, errors, and contracts."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import visit_routes
from api.data_app import create_app
from api.visit_routes import get_service
from config import DATA_DIR, EVALUATE_PATH, TODAY_ISO, VIS_PROTOCOL_PATH
from data_engine.service import VisitDataService
from data_engine.visit_list import run_visit_pipeline
from scripts.generate_visit_list import generate_production_visit_list

_PIPELINE_FILES = (
    VIS_PROTOCOL_PATH,
    DATA_DIR / "ashas.csv",
    DATA_DIR / "households.csv",
    DATA_DIR / "household_register.csv",
)
_DEV_TRUTH_VISIT_FILES = (
    DATA_DIR / "dev_truth_visit_list.csv",
    DATA_DIR / "dev_truth_visit_scope.csv",
)


def _require_files(*paths: Path) -> None:
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        pytest.skip(f"Requires missing local/pack files: {', '.join(missing)}")


def test_production_csv_generation_and_preserves_other_files(tmp_path):
    _require_files(*_PIPELINE_FILES, *_DEV_TRUTH_VISIT_FILES, EVALUATE_PATH)
    # Pre-seed an AI answer file in tmp_path to verify it is never overwritten
    sentinel = tmp_path / "H5_answers.jsonl"
    sentinel.write_text('{"sentinel": true}\n', encoding="utf-8")

    res1 = generate_production_visit_list(out_dir=tmp_path)
    res2 = generate_production_visit_list(out_dir=tmp_path)

    assert res1["status"] == "PUBLISHED"
    assert res1["sha256"] == res2["sha256"]
    assert res1["dev_exact_match_rate"] == 1.0
    assert res1["format_validation"]["is_valid"] is True
    assert res1["format_validation"]["columns"] == ["member_id", "due_item", "priority"]
    assert res1["format_validation"]["row_count"] == 346
    assert res1["format_validation"]["duplicate_pairs"] == 0
    assert res1["format_validation"]["priorities_present"] == [1, 2, 3]
    assert sentinel.read_text(encoding="utf-8") == '{"sentinel": true}\n'


def test_api_health_and_ashas():
    _require_files(*_PIPELINE_FILES)
    client = TestClient(create_app())

    h = client.get("/v1/data/health")
    assert h.status_code == 200
    h_json = h.json()
    assert h_json["status"] == "ok"
    assert h_json["reference_date"] == TODAY_ISO
    assert h_json["offline"] is True
    assert h_json["synthetic_data_only"] is True
    assert h_json["counts"] == {
        "ashas": 5,
        "households": 500,
        "members": 2234,
        "visit_list_items": 346,
    }

    a = client.get("/v1/data/ashas")
    assert a.status_code == 200
    a_json = a.json()
    assert a_json["total"] == 5
    multi = next(x for x in a_json["ashas"] if x["asha_id"] == "ASHA-KQXR")
    assert multi["villages"] == ["Navagaon Khurd", "Sitapahari"]


def test_api_visit_list_filters_and_asha_household_member_links():
    _require_files(*_PIPELINE_FILES)
    client = TestClient(create_app())

    # Retrieve visit list for ASHA-096P
    v_res = client.get("/v1/data/visit-list", params={"asha_id": "ASHA-096P"})
    assert v_res.status_code == 200
    v_json = v_res.json()
    assert v_json["asha"]["asha_id"] == "ASHA-096P"
    assert v_json["total_items"] > 0
    assert all(item["asha_id"] == "ASHA-096P" for item in v_json["items"])

    # Priority filter
    p1_res = client.get("/v1/data/visit-list", params={"asha_id": "ASHA-096P", "priority": 1})
    assert p1_res.status_code == 200
    assert all(item["priority"] == 1 for item in p1_res.json()["items"])

    # Households for ASHA-096P
    hh_res = client.get("/v1/data/households", params={"asha_id": "ASHA-096P"})
    assert hh_res.status_code == 200
    hhs = hh_res.json()["households"]
    assert len(hhs) > 0
    first_hh = hhs[0]["household_id"]

    hh_det = client.get(f"/v1/data/households/{first_hh}")
    assert hh_det.status_code == 200
    hh_det_json = hh_det.json()
    assert hh_det_json["household"]["asha_id"] == "ASHA-096P"
    assert len(hh_det_json["members"]) == hh_det_json["household"]["members_count"]


def test_api_multiple_items_empty_visit_list_and_missing_values():
    _require_files(*_PIPELINE_FILES)
    client = TestClient(create_app())

    # Member with multiple due items (5 vaccines)
    m_multi = client.get("/v1/data/members/M-0MYB29J5")
    assert m_multi.status_code == 200
    mm_json = m_multi.json()
    assert mm_json["due_items_count"] == 5
    assert {i["due_item"] for i in mm_json["due_items"]} == {
        "OPV-3",
        "PCV-2",
        "Penta-3",
        "RVV-3",
        "fIPV-2",
    }

    # Member with blank last_bp_check_date and blank last_bp_reading -> preserved as null (not fabricated)
    m_blank = client.get("/v1/data/members/M-HIGW1U52")
    assert m_blank.status_code == 200
    mb_json = m_blank.json()
    assert mb_json["member"]["ncd_condition"] == "HTN"
    assert mb_json["member"]["last_bp_check_date"] is None
    assert mb_json["member"]["last_bp_reading"] is None
    assert mb_json["due_items"][0]["due_item"] == "BP-followup"
    assert mb_json["due_items"][0]["due_date"] is None

    # Member with zero due items -> clean empty list []
    dbg_ids = set(get_service()._dbg["member_id"])
    no_due_id = next(mid for mid in get_service()._member_rows if mid not in dbg_ids)
    m_empty = client.get(f"/v1/data/members/{no_due_id}")
    assert m_empty.status_code == 200
    assert m_empty.json()["due_items_count"] == 0
    assert m_empty.json()["due_items"] == []

    # Synthetic service with zero due items for an ASHA -> empty list []
    base = run_visit_pipeline()
    empty_res = base
    empty_res.visit_items = []
    empty_res.debug_df = empty_res.debug_df.iloc[0:0]
    empty_res.submission_df = empty_res.submission_df.iloc[0:0]
    svc_empty = VisitDataService(pipeline_result=empty_res)
    out = svc_empty.get_visit_list_for_asha("ASHA-096P")
    assert out["total_items"] == 0
    assert out["items"] == []


def test_api_unknown_ids_and_invalid_params_do_not_leak_paths():
    _require_files(*_PIPELINE_FILES)
    client = TestClient(create_app())

    for url in (
        "/v1/data/visit-list?asha_id=ASHA-NOPE",
        "/v1/data/households?asha_id=ASHA-NOPE",
        "/v1/data/households/HH-NOPE",
        "/v1/data/members/M-NOPE",
    ):
        resp = client.get(url)
        assert resp.status_code == 404
        body = resp.text
        assert "Zenith-Venlix" not in body and "C:\\" not in body

    # Invalid priority & status -> 400
    bad_p = client.get("/v1/data/visit-list", params={"asha_id": "ASHA-096P", "priority": 9})
    assert bad_p.status_code == 400

    bad_s = client.get("/v1/data/visit-list", params={"asha_id": "ASHA-096P", "status": "later"})
    assert bad_s.status_code == 400

    bad_v = client.get(
        "/v1/data/visit-list",
        params={"asha_id": "ASHA-096P", "village": "OtherVillage"},
    )
    assert bad_v.status_code == 400

    # Missing required query param -> 422
    miss = client.get("/v1/data/visit-list")
    assert miss.status_code == 422


def test_api_asha_login_uses_loaded_register_data():
    _require_files(*_PIPELINE_FILES)
    client = TestClient(create_app())

    ok = client.post(
        "/v1/data/auth/login",
        json={"asha_id": "asha-096p", "asha_name": "  Sunaina   Devi "},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["reference_date"] == TODAY_ISO
    assert body["user"]["asha_id"] == "ASHA-096P"
    assert body["user"]["display_name"] == "Sunaina Devi"
    assert body["user"]["role"] == "ASHA_WORKER"
    assert body["user"]["assigned_villages"] == ["Amrapur"]

    bad_name = client.post(
        "/v1/data/auth/login",
        json={"asha_id": "ASHA-096P", "asha_name": "Wrong Name"},
    )
    assert bad_name.status_code == 401

    bad_id = client.post(
        "/v1/data/auth/login",
        json={"asha_id": "ASHA-NOPE", "asha_name": "Sunaina Devi"},
    )
    assert bad_id.status_code == 401


def test_api_asha_login_isolated_register_data(monkeypatch):
    reg = pd.DataFrame(
        [
            {
                "member_id": "M-1",
                "name": "Test Member",
                "household_id": "HH-1",
                "house_no": "A-1",
                "village": "Amrapur",
                "asha_id": "ASHA-TEST1",
                "asha_name": "Kiran Devi",
                "head_member_id": "M-1",
                "head_name": "Test Member",
            }
        ]
    )
    fake_res = SimpleNamespace(enriched_register=reg, debug_df=pd.DataFrame(), visit_items=[])
    svc = VisitDataService(pipeline_result=fake_res)
    monkeypatch.setattr(visit_routes, "get_service", lambda: svc)

    client = TestClient(create_app())
    ok = client.post(
        "/v1/data/auth/login",
        json={"asha_id": "asha-test1", "asha_name": " kiran   devi "},
    )
    assert ok.status_code == 200
    assert ok.json()["user"] == {
        "id": "ASHA-TEST1",
        "identifier": "ASHA-TEST1",
        "display_name": "Kiran Devi",
        "role": "ASHA_WORKER",
        "asha_id": "ASHA-TEST1",
        "assigned_villages": ["Amrapur"],
        "households_count": 1,
        "members_count": 1,
    }

    bad = client.post(
        "/v1/data/auth/login",
        json={"asha_id": "ASHA-TEST1", "asha_name": "Other Person"},
    )
    assert bad.status_code == 401
