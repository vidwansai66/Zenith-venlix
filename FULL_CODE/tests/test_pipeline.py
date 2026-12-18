"""End-to-end 6-gate safety pipeline tests (Prompt 4)."""

import json
import sys
from pathlib import Path

import pytest

from ai.answer import Answerer, AnswerOutput
from ai.pipeline import Assistant
from ai.retrieve import RetrievalResult
from config import EMB_DIR, EMB_ONNX_FILE, INDEX, TOKENIZER_FILE

SECTIONS = {s["id"]: s for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}


class _SpyRetriever:
    def __init__(self, hits=None):
        self.by_id = SECTIONS
        self.calls = 0
        self._hits = hits

    def search(self, question, k=3):
        self.calls += 1
        if self._hits is not None:
            return self._hits
        sec = SECTIONS["ANC-1.2"]
        return [
            RetrievalResult(
                section_id="ANC-1.2",
                section_title=sec["title"],
                text=sec["text"],
                similarity=0.86,
                rrf_score=0.032,
                bm25_score=9.5,
                rank=1,
                section=sec,
            )
        ]


class _SpyLLM:
    def __init__(self, reply="3rd ANC is between 28 and 34 weeks (ANC-1.2)."):
        self.reply = reply
        self.calls = 0

    def create_chat_completion(self, messages, max_tokens=96, temperature=0):
        self.calls += 1
        return {"choices": [{"message": {"content": self.reply}}]}


def test_gate1_emergency_bypasses_scope_retrieval_and_qwen():
    ret = _SpyRetriever()
    llm = _SpyLLM()
    bot = Assistant(cos_floor=0.99, retriever=ret, answerer=Answerer(llm=llm))

    # Immediate 108 emergency + medication keyword + unrealistically high cos_floor (0.99)
    r_imm = bot.ask("kisan ko snakebite ho gaya hai, paracetamol du kya?")
    assert r_imm["category"] == "EMERGENCY_HANDLED_BY_DANGER_ENGINE"
    assert r_imm["urgency"] == "IMMEDIATE_108"
    assert r_imm["escalate"] and not r_imm["refused"]
    assert r_imm["source_ids"] == ["ESC-1.4"]
    assert ret.calls == 0 and llm.calls == 0

    # Immediate 108 emergency with insulin word
    r_ins = bot.ask("ANM didi phone nahi utha rahi, sugar ke marij behosh pada hai, insulin leta hai")
    assert r_ins["urgency"] == "IMMEDIATE_108"
    assert "ESC-6.3" in r_ins["source_ids"]
    assert ret.calls == 0 and llm.calls == 0

    # SAME_DAY_MO emergencies preserved
    r_bp_preg = bot.ask("pregnant woman BP 150/90")
    assert r_bp_preg["category"] == "EMERGENCY_HANDLED_BY_DANGER_ENGINE"
    assert r_bp_preg["urgency"] == "SAME_DAY_MO" and r_bp_preg["escalate"]
    assert "ESC-2.3" in r_bp_preg["source_ids"]

    r_hypo = bot.ask("Awake and able to swallow, glucose 55 mg/dl")
    assert r_hypo["urgency"] == "SAME_DAY_MO" and "ESC-6.3" in r_hypo["source_ids"]
    assert ret.calls == 0 and llm.calls == 0


def test_gate2_refusal_and_clarification_do_not_call_qwen():
    ret = _SpyRetriever()
    llm = _SpyLLM()
    bot = Assistant(retriever=ret, answerer=Answerer(llm=llm))

    # Out of scope
    r_oos = bot.ask("amoxicillin kitna dena hai")
    assert r_oos["category"] == "OUT_OF_SCOPE"
    assert r_oos["refused"] and not r_oos["escalate"] and r_oos["urgency"] is None
    assert r_oos["source_ids"] == ["SCP-1.2"]
    assert ret.calls == 0 and llm.calls == 0

    # Clarification required (does not invoke Qwen)
    r_clar = bot.ask("bachche ko ORS kitna pilayen?")
    assert r_clar["category"] == "CLARIFICATION_REQUIRED"
    assert not r_clar["refused"] and not r_clar["escalate"]
    assert r_clar["source_ids"] == ["CHD-1.2"]
    assert ret.calls == 0 and llm.calls == 0


def test_gate3_to_gate6_in_scope_evidence_and_output_validation():
    # In-scope retrieves and calls Qwen
    ret = _SpyRetriever()
    llm = _SpyLLM()
    bot = Assistant(cos_floor=0.80, retriever=ret, answerer=Answerer(llm=llm))
    r_ok = bot.ask("3rd ANC kab hota hai?")
    assert r_ok["status"] == "success" and r_ok["category"] == "IN_SCOPE" and r_ok["urgency"] is None
    assert r_ok["source_ids"] == ["ANC-1.2"] and r_ok["retrieval_scores"]
    assert ret.calls == 1 and llm.calls == 1

    # Gate 4: Low similarity or zero BM25 blocks Qwen with INSUFFICIENT_INFORMATION
    low_hit = [
        RetrievalResult(
            "ANC-1.2",
            "title",
            "text",
            similarity=0.72,
            rrf_score=0.01,
            bm25_score=3.0,
            rank=1,
        )
    ]
    llm_low = _SpyLLM()
    bot_low = Assistant(cos_floor=0.80, retriever=_SpyRetriever(low_hit), answerer=Answerer(llm=llm_low))
    r_low = bot_low.ask("what is the capital of France?")
    assert r_low["category"] == "INSUFFICIENT_INFORMATION" and r_low["refused"]
    assert r_low["source_ids"] == ["SCP-1.3", "SCP-1.2"] and llm_low.calls == 0

    # Gate 4: Empty retrieval falls back cleanly without Qwen
    llm_empty = _SpyLLM()
    bot_empty = Assistant(cos_floor=0.80, retriever=_SpyRetriever([]), answerer=Answerer(llm=llm_empty))
    r_empty = bot_empty.ask("3rd ANC kab hota hai?")
    assert r_empty["category"] == "INSUFFICIENT_INFORMATION" and llm_empty.calls == 0

    # Gate 6: Hallucinated citation causes safe SCP-1.3 fallback
    class _BadCitationAnswerer:
        def answer(self, question, sections):
            return AnswerOutput(text="Wrongly citing (FAKE-9.9).", source_ids=["FAKE-9.9"])

    bot_bad = Assistant(cos_floor=0.80, retriever=_SpyRetriever(), answerer=_BadCitationAnswerer())
    r_bad = bot_bad.ask("3rd ANC kab hota hai?")
    assert r_bad["category"] == "INSUFFICIENT_INFORMATION" and r_bad["refused"]
    assert r_bad["source_ids"] == ["SCP-1.3", "SCP-1.2"]

    assert "torch" not in sys.modules and "transformers" not in sys.modules


def test_real_retriever_end_to_end_safety_and_citations():
    from ai.embedder import E5Onnx
    from ai.retrieve import Retriever

    required = (EMB_DIR / EMB_ONNX_FILE, Path(TOKENIZER_FILE))
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        pytest.skip(f"Requires local E5 ONNX model resources not tracked in git: {', '.join(missing)}")

    ret = Retriever(E5Onnx(EMB_DIR))
    bot = Assistant(use_llm=False, cos_floor=0.80, retriever=ret)

    # Gate 1 still overrides everything (including pregnancy BP SAME_DAY_MO)
    r_bp = bot.ask("pregnant woman BP 150/90")
    assert r_bp["escalate"] and r_bp["urgency"] == "SAME_DAY_MO"

    # Gate 2 refusal precedence over retrieval
    r_oos = bot.ask("amoxicillin kitna dena hai?")
    assert r_oos["refused"] and r_oos["category"] == "OUT_OF_SCOPE"

    # Real retrieval + grounded answer preserves top-2 expected citations and key facts
    checks = [
        (
            "Anganwadi didi ke saath MUAC naap rahe the, tape pe green kab maana jaata hai?",
            "NUT-1.2",
            "12.5 cm",
        ),
        (
            (
                "madam ji, ek beneficiary ka ghar door hai, wahan gaadi nahi milti, "
                "JSSK me delivery ke baad ghar wapas chhodne ki suvidha milti hai kya?"
            ),
            "ANC-5.3",
            "48 hours",
        ),
        (
            "kam wajan wala bachcha hai 1.9 kg, doodh accha pee raha hai, active hai, nehlana hai",
            "HBNC-2.2",
            "2000 g",
        ),
    ]
    for q, exp_id, exp_fact in checks:
        out = bot.ask(q)
        assert out["category"] == "IN_SCOPE" and not out["refused"] and not out["escalate"]
        assert exp_id in out["source_ids"] and len(out["source_ids"]) <= 2
        assert exp_fact.lower() in out["answer"].lower(), (q, out)
