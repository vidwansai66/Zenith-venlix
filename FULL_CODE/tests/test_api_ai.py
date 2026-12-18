"""FastAPI tests for Swasthya Saathi AI service (Prompt 7)."""

from __future__ import annotations

import json
import sys

from fastapi.testclient import TestClient

import scripts.export_openapi as export_openapi_mod
from ai.answer import Answerer
from ai.pipeline import Assistant
from ai.retrieve import RetrievalResult
from api import main as api_main
from api.main import NOTICE, _allowed_origins, app, get_assistant
from config import INDEX, ROOT
from scripts.export_openapi import main as export_openapi_main

SECTIONS = {s["id"]: s for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}


class _FastRetriever:
    def __init__(self, hits=None):
        self.by_id = SECTIONS
        self._hits = hits

    def search(self, question: str, k: int = 3):
        if self._hits is not None:
            return self._hits
        sec = SECTIONS["ANC-1.2"]
        return [
            RetrievalResult(
                section_id="ANC-1.2",
                section_title=sec["title"],
                text=sec["text"],
                similarity=0.88,
                rrf_score=0.95,
                bm25_score=10.5,
                rank=1,
                section=sec,
            )
        ]


class _FastLLM:
    def create_chat_completion(self, messages, max_tokens=96, temperature=0):
        return {"choices": [{"message": {"content": "3rd ANC is between 28 and 34 weeks (ANC-1.2)."}}]}


def _make_mock_assistant(hits=None) -> Assistant:
    return Assistant(retriever=_FastRetriever(hits=hits), answerer=Answerer(llm=_FastLLM()))


def test_health_and_cors_never_wildcard(monkeypatch):
    monkeypatch.setenv("H5_LAZY_LOAD", "1")
    with TestClient(app) as client:
        res = client.get("/v1/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok"
        assert body["offline"] is True
        assert body["service"] == "swasthya-saathi-ai"
        assert body["model"]
        assert body["llm_loaded"] is False
        assert isinstance(body["sections_count"], int) and body["sections_count"] > 0

    monkeypatch.setenv("ALLOWED_ORIGINS", "*, http://localhost:3000, http://127.0.0.1:3000")
    origins = _allowed_origins()
    assert "*" not in origins
    assert origins == ["http://localhost:3000", "http://127.0.0.1:3000"]


def test_ask_both_request_shapes_and_frontend_contract(monkeypatch):
    monkeypatch.setenv("H5_LAZY_LOAD", "1")
    bot = _make_mock_assistant()
    app.dependency_overrides[get_assistant] = lambda: bot
    try:
        with TestClient(app) as client:
            # 1) Prompt 7 format: {"question": ...} (Hinglish localized + English protocol preserved)
            r1 = client.post("/v1/ask", json={"question": "3rd ANC kab hota hai?"})
            assert r1.status_code == 200
            d1 = r1.json()
            assert d1["route"] == "IN_SCOPE" and d1["category"] == "IN_SCOPE"
            assert d1["urgency"] is None and not d1["escalate"] and not d1["refused"]
            assert d1["cited_section_ids"] == ["ANC-1.2"]
            assert d1["citations"] == [{"id": "ANC-1.2", "title": SECTIONS["ANC-1.2"]["title"]}]
            assert d1["notice"] == NOTICE
            assert "28–34 hafte" in d1["answer_text"]
            assert d1["metadata"]["detected_language"] == "hinglish"
            assert "28 and 34 weeks" in d1["metadata"]["english_protocol_answer"]
            assert isinstance(d1["latency_ms"], float)

            # 1b) English query preserves English answer_text
            r_en = client.post("/v1/ask", json={"question": "When is the 3rd ANC check-up?"})
            assert r_en.status_code == 200
            d_en = r_en.json()
            assert "28 and 34 weeks" in d_en["answer_text"]
            assert d_en["metadata"]["detected_language"] == "english"

            # 2) Frontend format: {"question_text": ..., "member_id": ...}
            r2 = client.post(
                "/v1/ask",
                json={"question_text": "3rd ANC kab hota hai?", "member_id": "M-123"},
            )
            assert r2.status_code == 200
            d2 = r2.json()
            assert d2["answer_text"] == d1["answer_text"]
            assert d2["cited_section_ids"] == ["ANC-1.2"]
            assert d2["metadata"]["member_id"] == "M-123"
            assert d2["metadata"]["route"] == "IN_SCOPE"
    finally:
        app.dependency_overrides.clear()


def test_ask_validation_rejects_invalid_and_empty_questions(monkeypatch):
    monkeypatch.setenv("H5_LAZY_LOAD", "1")
    bot = _make_mock_assistant()
    app.dependency_overrides[get_assistant] = lambda: bot
    try:
        with TestClient(app) as client:
            for payload in [
                {},
                {"question": ""},
                {"question": "   "},
                {"question": "a"},
                {"question_text": ""},
                {"question_text": "x" * 1001},
            ]:
                assert client.post("/v1/ask", json=payload).status_code == 422, payload
    finally:
        app.dependency_overrides.clear()


def test_emergency_immediate_108_same_day_mo_refusal_and_insufficient(monkeypatch):
    monkeypatch.setenv("H5_LAZY_LOAD", "1")
    bot = _make_mock_assistant()
    app.dependency_overrides[get_assistant] = lambda: bot
    try:
        with TestClient(app) as client:
            # IMMEDIATE_108
            r_imm = client.post(
                "/v1/ask",
                json={"question_text": "kisan ko snakebite ho gaya hai, paracetamol du kya?"},
            )
            assert r_imm.status_code == 200
            j_imm = r_imm.json()
            assert j_imm["escalate"] and not j_imm["refused"]
            assert j_imm["urgency"] == "IMMEDIATE_108"
            assert j_imm["route"] == "EMERGENCY_HANDLED_BY_DANGER_ENGINE"
            assert j_imm["cited_section_ids"] == ["ESC-1.4"]
            assert "108/102" in j_imm["redirect_target"]

            # SAME_DAY_MO
            r_sd = client.post("/v1/ask", json={"question": "pregnant woman BP 150/90"})
            assert r_sd.status_code == 200
            j_sd = r_sd.json()
            assert j_sd["escalate"] and not j_sd["refused"]
            assert j_sd["urgency"] == "SAME_DAY_MO"
            assert "ESC-2.3" in j_sd["cited_section_ids"]
            assert "Same Day" in j_sd["redirect_target"]

            # OUT_OF_SCOPE refusal
            r_oos = client.post("/v1/ask", json={"question_text": "amoxicillin kitna dena hai?"})
            assert r_oos.status_code == 200
            j_oos = r_oos.json()
            assert j_oos["refused"] and not j_oos["escalate"]
            assert j_oos["route"] == "OUT_OF_SCOPE"
            assert j_oos["cited_section_ids"] == ["SCP-1.2"]
            assert j_oos["redirect_target"]

        # INSUFFICIENT_INFORMATION (low retrieval confidence)
        low_hits = [
            RetrievalResult(
                "ANC-1.2",
                "t",
                "text",
                similarity=0.60,
                rrf_score=0.1,
                bm25_score=0.0,
                rank=1,
            )
        ]
        app.dependency_overrides[get_assistant] = lambda: _make_mock_assistant(hits=low_hits)
        with TestClient(app) as client:
            r_ins = client.post("/v1/ask", json={"question": "what is the capital of France?"})
            assert r_ins.status_code == 200
            j_ins = r_ins.json()
            assert j_ins["refused"] and not j_ins["escalate"]
            assert j_ins["route"] == "INSUFFICIENT_INFORMATION"
            assert j_ins["cited_section_ids"] == ["SCP-1.3", "SCP-1.2"]
    finally:
        app.dependency_overrides.clear()


def test_sections_endpoint_compatible_fields_and_404(monkeypatch):
    monkeypatch.setenv("H5_LAZY_LOAD", "1")
    bot = _make_mock_assistant()
    app.dependency_overrides[get_assistant] = lambda: bot
    try:
        with TestClient(app) as client:
            ok = client.get("/v1/sections/ANC-1.2")
            assert ok.status_code == 200
            body = ok.json()
            assert body["id"] == "ANC-1.2"
            assert body["section_id"] == "ANC-1.2"
            assert body["title"] == SECTIONS["ANC-1.2"]["title"]
            assert body["text"] == SECTIONS["ANC-1.2"]["text"]
            assert body["content"] == SECTIONS["ANC-1.2"]["text"]
            assert body["document"] == "01_ANC_antenatal_care"

            miss = client.get("/v1/sections/NOPE-9.9")
            assert miss.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_lifecycle_shared_assistant_lazy_mode_and_openapi_export(tmp_path, monkeypatch):
    calls = 0

    class _SpyAssistant:
        by_id = SECTIONS

        def __init__(self, **_kwargs):
            nonlocal calls
            calls += 1

        def ask(self, q):
            return {
                "category": "IN_SCOPE",
                "urgency": None,
                "answer_text": "3rd ANC between 28 and 34 weeks (ANC-1.2).",
                "cited_section_ids": ["ANC-1.2"],
                "escalate": False,
                "refused": False,
                "reason": "ok",
                "danger_hits": [],
                "latency_ms": 1.0,
            }

    api_main.get_assistant.cache_clear()
    monkeypatch.setattr(api_main, "Assistant", _SpyAssistant)

    # 1) H5_LAZY_LOAD=1 does not initialize Assistant on startup
    monkeypatch.setenv("H5_LAZY_LOAD", "1")
    with TestClient(app) as client:
        assert calls == 0
        assert client.get("/v1/health").status_code == 200
        assert calls == 0

    # 2) Normal mode initializes once on startup and reuses shared instance across requests
    monkeypatch.setenv("H5_LAZY_LOAD", "0")
    with TestClient(app) as client:
        assert calls == 1
        assert client.post("/v1/ask", json={"question": "3rd ANC kab hota hai?"}).status_code == 200
        assert client.post("/v1/ask", json={"question_text": "3rd ANC kab hota hai?"}).status_code == 200
        assert calls == 1

    api_main.get_assistant.cache_clear()

    # 3) OpenAPI export succeeds in isolated tmp_path and documents all required routes
    (tmp_path / "FULL_CODE" / "api").mkdir(parents=True)
    monkeypatch.setattr(export_openapi_mod, "ROOT", tmp_path)
    assert export_openapi_main() == 0
    spec_path = tmp_path / "FULL_CODE" / "api" / "openapi.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    assert "/v1/health" in spec["paths"]
    assert "/v1/ask" in spec["paths"]
    assert "/v1/sections/{sid}" in spec["paths"]
    assert "torch" not in sys.modules and "transformers" not in sys.modules


def test_canonical_main_and_ai_app_share_single_assistant(monkeypatch):
    import api.ai_app as ai_app
    import api.main as api_main

    assert ai_app.app is api_main.app
    assert ai_app.create_app is api_main.create_app

    calls = 0

    class _SpyAssistant:
        use_llm = False

        def __init__(self, **_kwargs):
            nonlocal calls
            calls += 1

        def ask(self, _q):
            return {
                "category": "IN_SCOPE",
                "urgency": None,
                "answer_text": "3rd ANC is between 28 and 34 weeks (ANC-1.2).",
                "cited_section_ids": ["ANC-1.2"],
                "escalate": False,
                "refused": False,
                "reason": "ok",
                "danger_hits": [],
                "latency_ms": 1.0,
            }

    api_main.get_assistant.cache_clear()
    monkeypatch.setattr(api_main, "Assistant", _SpyAssistant)
    monkeypatch.setenv("H5_LAZY_LOAD", "0")

    with TestClient(api_main.app) as c_main, TestClient(ai_app.app) as c_compat:
        assert calls == 1
        r1 = c_main.post("/v1/ask", json={"question": "When is the 3rd ANC check-up?"})
        r2 = c_compat.post("/v1/ask", json={"question_text": "When is the 3rd ANC check-up?"})
        assert r1.status_code == 200 and r2.status_code == 200
        assert calls == 1

    api_main.get_assistant.cache_clear()


def test_multilingual_ask_supports_all_five_languages(monkeypatch):
    import api.main as api_main

    class _Stub:
        use_llm = False

        def ask(self, _q):
            return {
                "category": "IN_SCOPE",
                "urgency": None,
                "answer_text": "3rd ANC is between 28 and 34 weeks (ANC-1.2).",
                "cited_section_ids": ["ANC-1.2"],
                "escalate": False,
                "refused": False,
                "reason": "ok",
                "danger_hits": [],
                "latency_ms": 1.0,
            }

    app.dependency_overrides[api_main.get_assistant] = lambda: _Stub()
    monkeypatch.setenv("H5_LAZY_LOAD", "1")
    cases = [
        ("When is the 3rd ANC check-up?", "english"),
        ("तीसरा ANC चेकअप कब होता है?", "hindi_script"),
        ("3rd ANC kab hota hai?", "hinglish"),
        ("మూడవ ANC పరీక్ష ఎప్పుడు చేస్తారు?", "telugu_script"),
        ("3rd ANC checkup eppudu chestaru?", "tenglish"),
    ]
    try:
        with TestClient(app) as client:
            for query, expected_lang in cases:
                res = client.post("/v1/ask", json={"question": query})
                assert res.status_code == 200, query
                data = res.json()
                assert data["metadata"]["detected_language"] == expected_lang
                assert "28 and 34 weeks" in data["metadata"]["english_protocol_answer"]
                assert data["cited_section_ids"] == ["ANC-1.2"]
    finally:
        app.dependency_overrides.clear()


def test_clean_imports_without_circular_dependency():
    import subprocess

    fc_dir = str(ROOT / "FULL_CODE")
    for stmt in (
        "import api.ai_routes, api.main, api.ai_app; assert api.ai_app.app is api.main.app",
        "import api.ai_app, api.main, api.ai_routes; assert api.ai_app.app is api.main.app",
    ):
        proc = subprocess.run(
            [sys.executable, "-c", stmt],
            cwd=fc_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
