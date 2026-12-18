"""Security, input-validation, CORS, and credential-rejection tests (no data/ or models/ required)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from ai.answer import Answerer
from ai.pipeline import Assistant
from ai.retrieve import RetrievalResult
from api.data_app import create_app as create_data_app
from api.main import app as ai_app
from api.main import get_assistant
from api.sync_store import FORBIDDEN_CREDENTIAL_KEYS, ServerSyncStore


class _StubRetriever:
    """Minimal retriever stub so API input validation tests run without data/ or models/."""

    def __init__(self) -> None:
        sec = {
            "id": "ANC-1.2",
            "title": "Minimum four ANC check-ups",
            "text": (
                "Every pregnant woman should have at least four ANC check-ups. 3rd check-up is between 28 and 34 weeks."
            ),
            "doc": "01_ANC_antenatal_care",
        }
        self.by_id = {"ANC-1.2": sec}

    def search(self, question: str, k: int = 3) -> list[RetrievalResult]:
        sec = self.by_id["ANC-1.2"]
        return [
            RetrievalResult(
                section_id="ANC-1.2",
                section_title=sec["title"],
                text=sec["text"],
                similarity=0.90,
                rrf_score=0.95,
                bm25_score=10.0,
                rank=1,
                section=sec,
            )
        ]


class _StubLLM:
    """Minimal LLM stub returning a deterministic grounded reply."""

    def create_chat_completion(
        self, messages: list[dict[str, str]], max_tokens: int = 96, temperature: int = 0
    ) -> dict:
        return {"choices": [{"message": {"content": "3rd ANC is between 28 and 34 weeks (ANC-1.2)."}}]}


class _StubVisitService:
    """Minimal visit service stub for unit testing ServerSyncStore without data/."""

    def get_visit_list_for_asha(self, asha_id: str) -> Dict[str, Any]:
        return {"asha_id": asha_id, "items": []}


def _mock_assistant() -> Assistant:
    return Assistant(retriever=_StubRetriever(), answerer=Answerer(llm=_StubLLM()), require_human_approval=False)


@pytest.mark.parametrize("bad_question", ["", "a", "   ", "x" * 1001])
def test_ask_rejects_question_length_out_of_bounds(monkeypatch: pytest.MonkeyPatch, bad_question: str) -> None:
    monkeypatch.setenv("H5_LAZY_LOAD", "1")
    ai_app.dependency_overrides[get_assistant] = _mock_assistant
    try:
        with TestClient(ai_app) as client:
            resp = client.post("/v1/ask", json={"question": bad_question})
            assert resp.status_code == 422
    finally:
        ai_app.dependency_overrides.clear()


def test_ask_rejects_member_id_over_64_and_accepts_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("H5_LAZY_LOAD", "1")
    ai_app.dependency_overrides[get_assistant] = _mock_assistant
    try:
        with TestClient(ai_app) as client:
            bad = client.post("/v1/ask", json={"question": "3rd ANC kab hota hai?", "member_id": "M" * 65})
            assert bad.status_code == 422

            ok_min = client.post("/v1/ask", json={"question": "ab", "member_id": "M" * 64})
            assert ok_min.status_code == 200
    finally:
        ai_app.dependency_overrides.clear()


def test_data_app_cors_strips_empty_origin_and_blocks_empty_header(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOWED_ORIGINS", ",http://localhost:3000")
    d_app = create_data_app()

    cors_mw = [m for m in d_app.user_middleware if m.cls is CORSMiddleware]
    assert len(cors_mw) == 1
    allow_origins = cors_mw[0].kwargs["allow_origins"]
    assert allow_origins == ["http://localhost:3000"]
    assert "" not in allow_origins

    client = TestClient(d_app)
    empty_origin = client.get("/v1/data/health", headers={"Origin": ""})
    assert "access-control-allow-origin" not in {k.lower() for k in empty_origin.headers}

    allowed_origin = client.get("/v1/data/health", headers={"Origin": "http://localhost:3000"})
    assert allowed_origin.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_data_app_cors_rejects_wildcard_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOWED_ORIGINS", "*,http://localhost:3000")
    d_app = create_data_app()

    cors_mw = [m for m in d_app.user_middleware if m.cls is CORSMiddleware]
    assert len(cors_mw) == 1
    allow_origins = cors_mw[0].kwargs["allow_origins"]
    assert allow_origins == ["http://localhost:3000"]
    assert "*" not in allow_origins

    client = TestClient(d_app)
    evil_origin = client.get("/v1/data/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in {k.lower() for k in evil_origin.headers}

    allowed_origin = client.get("/v1/data/health", headers={"Origin": "http://localhost:3000"})
    assert allowed_origin.headers.get("access-control-allow-origin") == "http://localhost:3000"


@pytest.mark.parametrize("cred_key", sorted(FORBIDDEN_CREDENTIAL_KEYS) + ["Password", "Access_Token"])
def test_sync_store_rejects_payloads_with_forbidden_credential_keys(tmp_path: Path, cred_key: str) -> None:
    store = ServerSyncStore(db_path=tmp_path / "sec_sync.sqlite", secret="sec-test-key")
    svc = _StubVisitService()
    res = store.process_batch(
        svc,  # type: ignore[arg-type]
        "ASHA-TEST",
        [
            {
                "operation_id": f"OP-CRED-{cred_key}",
                "operation_type": "visit_completion",
                "entity_key": "M-1::ANC-1",
                "asha_id": "ASHA-TEST",
                "payload": {
                    "member_id": "M-1",
                    "due_item": "ANC-1",
                    cred_key: "dummy-value",
                },
            }
        ],
    )
    assert res["accepted_count"] == 0
    assert res["rejected_count"] == 1
    assert res["receipts"][0]["status"] == "rejected"
    assert "Credentials or tokens" in res["receipts"][0]["detail"]
