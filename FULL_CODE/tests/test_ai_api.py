"""API tests for Akhil's FastAPI wrapper (/v1/health, /v1/ask, /v1/sections/{id})."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from api import ai_routes
from api.ai_app import create_app


class _StubAssistant:
    def __init__(self) -> None:
        self.ans = SimpleNamespace(llm=object())
        self.calls: list[str] = []

    def ask(self, question: str) -> dict:
        self.calls.append(question)
        q_lower = question.lower()
        if "jhatke" in q_lower:
            return {
                "status": "OK",
                "category": "EMERGENCY_HANDLED_BY_DANGER_ENGINE",
                "urgency": "IMMEDIATE_108",
                "answer_text": "Danger sign detected: convulsions/jhatke. Call 108 and refer immediately (ESC-1.4).",
                "cited_section_ids": ["ESC-1.4"],
                "source_ids": ["ESC-1.4"],
                "escalate": True,
                "refused": False,
                "latency_ms": 1.2,
                "reason": "convulsions",
                "danger_hits": ["ESC-1.4"],
                "retrieval_scores": [],
            }
        if "paracetamol" in q_lower:
            return {
                "status": "OK",
                "category": "OUT_OF_SCOPE",
                "urgency": "NONE",
                "answer_text": (
                    "Prescription drug dosing is outside ASHA protocol scope. Refer to Medical Officer (SCP-1.1)."
                ),
                "cited_section_ids": ["SCP-1.1"],
                "source_ids": ["SCP-1.1"],
                "escalate": False,
                "refused": True,
                "latency_ms": 2.0,
                "reason": "dose",
                "danger_hits": [],
                "retrieval_scores": [],
            }
        return {
            "status": "OK",
            "category": "IN_SCOPE",
            "urgency": "NONE",
            "answer_text": "3rd ANC check-up is recommended between 28 and 34 weeks (ANC-1.2).",
            "cited_section_ids": ["ANC-1.2"],
            "source_ids": ["ANC-1.2"],
            "escalate": False,
            "refused": False,
            "latency_ms": 12.5,
            "reason": None,
            "danger_hits": [],
            "retrieval_scores": [{"section_id": "ANC-1.2", "similarity": 0.91}],
        }


def test_ai_health_ask_and_sections(monkeypatch):
    stub = _StubAssistant()
    monkeypatch.setattr(ai_routes, "get_assistant", lambda: stub)

    client = TestClient(create_app())

    health = client.get("/v1/health")
    assert health.status_code == 200
    h_json = health.json()
    assert h_json["status"] == "ok"
    assert h_json["offline"] is True
    assert h_json["sections_count"] > 0

    in_scope = client.post(
        "/v1/ask",
        json={"question_text": "3rd ANC kab hota hai?", "member_id": "MEM-101"},
    )
    assert in_scope.status_code == 200
    res1 = in_scope.json()
    assert res1["escalate"] is False
    assert res1["refused"] is False
    assert res1["cited_section_ids"] == ["ANC-1.2"]
    assert res1["metadata"]["member_id"] == "MEM-101"
    assert res1["redirect_target"] is None

    danger_res = client.post("/v1/ask", json={"question_text": "baby ko jhatke aa rahe hai"})
    assert danger_res.status_code == 200
    assert danger_res.json()["escalate"] is True
    assert danger_res.json()["refused"] is False
    assert danger_res.json()["cited_section_ids"] == ["ESC-1.4"]

    oos_res = client.post("/v1/ask", json={"question_text": "paracetamol kitna du?"})
    assert oos_res.status_code == 200
    r3 = oos_res.json()
    assert r3["refused"] is True
    assert r3["escalate"] is False
    assert r3["redirect_target"]
    assert r3["metadata"]["redirect_target"] == r3["redirect_target"]

    empty_res = client.post("/v1/ask", json={"question_text": "   "})
    assert empty_res.status_code == 422

    sec = client.get("/v1/sections/ANC-1.2")
    assert sec.status_code == 200
    s_json = sec.json()
    assert s_json["section_id"] == "ANC-1.2"
    assert "28 and 34 weeks" in s_json["content"]

    missing_sec = client.get("/v1/sections/NOPE-999")
    assert missing_sec.status_code == 404


def test_multilingual_detection_expansion_and_reply_matching(monkeypatch):
    from api.multilingual import detect_language, expand_for_pipeline

    assert detect_language("What is checked at ANC?") == "english"
    assert detect_language("ANC check-up me Hb aur urine kyon check karte hai?") == "hinglish"
    assert detect_language("बच्चे को झटके आ रहे हैं") == "hindi_script"
    assert detect_language("ANC checkup lo Hb mariyu BP enduku check chestaru?") == "tenglish"
    assert detect_language("Nak heartattack ochindhi") == "tenglish"
    assert detect_language("BP ekkuva unte em cheyyali?") == "tenglish"
    assert detect_language("Tell me about ANC check-ups") == "english"
    assert detect_language("గర్భిణి స్త్రీకి రక్తస్రావం అవుతోంది") == "telugu_script"

    expanded = expand_for_pipeline("గర్భిణి స్త్రీకి రక్తస్రావం అవుతోంది", "telugu_script")
    assert "pregnant" in expanded and "bleeding" in expanded
    expanded_heart = expand_for_pipeline("Nak heartattack ochindhi", "tenglish")
    assert "chest pain" in expanded_heart

    # Verify all 107 protocol sections have complete multilingual translations.
    import json

    from api.multilingual import _SECTION_SUMMARIES
    from config import INDEX

    sec_ids = {s["id"] for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}
    assert sec_ids.issubset(set(_SECTION_SUMMARIES))
    for sid in sec_ids:
        entry = _SECTION_SUMMARIES[sid]
        for key in ("hinglish", "hindi_script", "tenglish", "telugu_script"):
            assert entry.get(key), f"Missing {key} summary for {sid}"

    stub = _StubAssistant()
    monkeypatch.setattr(ai_routes, "get_assistant", lambda: stub)
    client = TestClient(create_app())

    r_hinglish = client.post(
        "/v1/ask",
        json={"question_text": "3rd ANC check-up kab aur kaise hota hai?"},
    )
    assert r_hinglish.status_code == 200
    j_h = r_hinglish.json()
    assert j_h["metadata"]["detected_language"] == "hinglish"
    assert "ANC-1.2" in j_h["answer_text"]
    assert "hafte" in j_h["answer_text"].lower()
    assert "3rd ANC check-up is recommended" not in j_h["answer_text"]

    r_tenglish = client.post(
        "/v1/ask",
        json={"question_text": "ANC check-up lo 3rd visit eppudu chestaru?"},
    )
    assert r_tenglish.status_code == 200
    j_t = r_tenglish.json()
    assert j_t["metadata"]["detected_language"] == "tenglish"
    assert "varalu" in j_t["answer_text"].lower()
    assert "3rd ANC check-up is recommended" not in j_t["answer_text"]

    r_te_danger = client.post(
        "/v1/ask",
        json={"question_text": "పిల్లవాడికి మూర్ఛ / jhatke వస్తున్నాయి"},
    )
    assert r_te_danger.status_code == 200
    j_td = r_te_danger.json()
    assert j_td["escalate"] is True
    assert j_td["metadata"]["detected_language"] == "telugu_script"
    assert "వెంటనే చంద్రాపురి జిల్లా ఆసుపత్రికి" in j_td["answer_text"]
    assert "Danger sign detected" not in j_td["answer_text"]

    r_hi_oos = client.post(
        "/v1/ask",
        json={"question_text": "बच्चे को paracetamol कितना दें?"},
    )
    assert r_hi_oos.status_code == 200
    j_ho = r_hi_oos.json()
    assert j_ho["refused"] is True
    assert j_ho["metadata"]["detected_language"] == "hindi_script"
    assert "दायरे से बाहर" in j_ho["answer_text"]
