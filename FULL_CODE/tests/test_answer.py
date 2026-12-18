"""Tests for grounded offline Answerer (Prompt 4)."""

import sys

import pytest

from ai.answer import INSUFFICIENT_FALLBACK, Answerer, grounded


class _MockLLM:
    def __init__(self, reply="", exc=None):
        self.reply = reply
        self.exc = exc
        self.calls = 0

    def create_chat_completion(self, messages, max_tokens=96, temperature=0):
        assert temperature == 0
        self.calls += 1
        if self.exc:
            raise self.exc
        return {"choices": [{"message": {"content": self.reply}}]}


SAMPLE_SECTIONS = [
    {
        "id": "ANC-1.2",
        "title": "Minimum four ANC check-ups",
        "text": (
            "Every pregnant woman should have at least four ANC check-ups. 3rd check-up is between 28 and 34 weeks."
        ),
        "doc": "01_ANC_antenatal_care",
    },
    {
        "id": "ANC-1.1",
        "title": "Early registration and EDD",
        "text": "Register every pregnancy within 12 weeks.",
        "doc": "01_ANC_antenatal_care",
    },
]


def test_grounded_validation_blocks_hallucinated_numbers_and_ids():
    assert grounded("3rd ANC is between 28 and 34 weeks (ANC-1.2).", SAMPLE_SECTIONS)
    assert not grounded("Give 500 mg tablet now (ANC-1.2).", SAMPLE_SECTIONS)
    assert not grounded("3rd ANC is between 28 and 34 weeks (FAKE-9.9).", SAMPLE_SECTIONS)
    assert not grounded("NOT_IN_PROTOCOL", SAMPLE_SECTIONS)
    assert not grounded("", SAMPLE_SECTIONS)


def test_answerer_uses_evidence_and_cites_valid_ids():
    llm = _MockLLM("3rd ANC check-up is done between 28 and 34 weeks (ANC-1.2).")
    ans = Answerer(llm=llm)
    out = ans.answer("3rd ANC kab hota hai?", SAMPLE_SECTIONS)
    assert not out.insufficient and out.used_llm and out.grounded_ok
    assert out.source_ids == ["ANC-1.2", "ANC-1.1"]
    assert "28 and 34 weeks" in out.text
    assert llm.calls == 1


def test_answerer_rejects_ungrounded_llm_numbers_but_preserves_protocol():
    llm = _MockLLM("Wait 99 weeks before check-up (ANC-1.2).")
    ans = Answerer(llm=llm)
    out = ans.answer("3rd ANC kab hota hai?", SAMPLE_SECTIONS)
    assert not out.insufficient and not out.grounded_ok
    assert "99" not in out.text
    assert "28 and 34 weeks" in out.text
    assert out.source_ids == ["ANC-1.2", "ANC-1.1"]


def test_answerer_handles_empty_evidence_and_unsupported_not_in_protocol():
    llm = _MockLLM("NOT_IN_PROTOCOL")
    ans = Answerer(llm=llm)

    out_empty = ans.answer("3rd ANC kab hota hai?", [])
    assert out_empty.insufficient
    assert out_empty.text == INSUFFICIENT_FALLBACK
    assert out_empty.source_ids == ["SCP-1.3", "SCP-1.2"]
    assert llm.calls == 0

    out_unsup = ans.answer("What antibiotic treats toothache?", SAMPLE_SECTIONS)
    assert out_unsup.insufficient
    assert out_unsup.source_ids == ["SCP-1.3", "SCP-1.2"]
    assert llm.calls == 1


def test_answerer_handles_missing_model_and_runtime_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        Answerer(llm_path=tmp_path / "missing.gguf", require_llm=True)

    ans_missing = Answerer(llm_path=tmp_path / "missing.gguf", require_llm=False)
    assert ans_missing.load_error
    out_safe = ans_missing.answer("3rd ANC kab hota hai?", SAMPLE_SECTIONS, allow_extractive_on_llm_error=False)
    assert out_safe.insufficient and out_safe.error

    llm_err = _MockLLM(exc=RuntimeError("CPU inference failed"))
    ans_err = Answerer(llm=llm_err)
    out_err = ans_err.answer("3rd ANC kab hota hai?", SAMPLE_SECTIONS, allow_extractive_on_llm_error=False)
    assert out_err.insufficient and "CPU inference failed" in out_err.error

    out_fb = ans_err.answer("3rd ANC kab hota hai?", SAMPLE_SECTIONS, allow_extractive_on_llm_error=True)
    assert not out_fb.insufficient and "28 and 34 weeks" in out_fb.text
    assert "torch" not in sys.modules and "transformers" not in sys.modules


def test_ten_key_fact_extractive_coverage_and_grounding():
    import json

    from ai.answer import extractive
    from config import INDEX

    by_id = {s["id"]: s for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}

    # Non-numeric rule ("empty stomach"), ordinal table rows ("36 weeks", "12.5 cm"), and long bullets ("48 hours")
    cases = [
        (
            "ORS pilate hi kabhi kabhi ulti kar deta hai, baaki doodh pee raha hai. kya karu?",
            ["CHD-1.2", "HBNC-2.1"],
            ["10 minutes"],
        ),
        (
            (
                "meri beneficiary subah jaldi kaam pe jaati hai, nashta nahi kar paati, "
                "calcium goli khali pet de skte h subah subah?"
            ),
            ["ANC-2.3", "ANC-2.2"],
            ["empty stomach"],
        ),
        (
            "Anganwadi didi ke saath MUAC naap rahe the, tape pe green kab maana jaata hai?",
            ["NUT-1.2", "NUT-1.1"],
            ["12.5 cm"],
        ),
        (
            "meri beneficiary ke 3 ANC ho chuke hai, koi takleef nahi, chautha ANC checkup kitne hafte pe karate hai?",
            ["ANC-1.2", "VIS-2.1"],
            ["36 weeks"],
        ),
        (
            (
                "sir, ek parivar mazdoori ke liye bahar gaya tha, 13 mahine ka bachcha hai, "
                "ghar pe khel raha hai, ek bhi penta nahi laga"
            ),
            ["IMM-2.2", "IMM-1.1"],
            ["one year", "1 year"],
        ),
        (
            (
                "ward 2 me ek bachche ko 9 mahine pe vitamin A ki pehli dose di thi, "
                "dusri dose ke baad aage kab kab deni hai?"
            ),
            ["IMM-2.4", "IMM-2.3"],
            ["every 6 months", "9 doses"],
        ),
        (
            (
                "ek baat poochni thi, meri beneficiary ko Td-1 abhi laga hai, haath pe thoda dard ho raha hai, "
                "Td ka doosra tika pregnancy me kitne din baad lagta hai?"
            ),
            ["ANC-2.5", "VIS-2.2"],
            ["4 weeks"],
        ),
        (
            "padosi block me JE ke tike lag rahe hai, JE ka tika hamare block me lagta hai kya?",
            ["IMM-2.4", "IMM-1.1"],
            ["not a JE-endemic district"],
        ),
        (
            "kal 3 jachcha ke ghar visit hai, ek ki delivery ghar pe hui thi, maa se visit pe kya kya poochna hai?",
            ["HBNC-3.1", "HBNC-1.1"],
            ["pads", "foul-smelling discharge"],
        ),
        (
            (
                "madam ji, ek beneficiary ka ghar door hai, wahan gaadi nahi milti, "
                "JSSK me delivery ke baad ghar wapas chhodne ki suvidha milti hai kya?"
            ),
            ["ANC-5.3", "ANC-5.1"],
            ["48 hours", "free"],
        ),
        (
            (
                "ANM didi phone nahi utha rahi, ek parivar abhi bahar se laut ke aaya hai, "
                "MR-1 chhoot gaya tha, unka bachcha 3 saal ka hai, ghar pe theek hai"
            ),
            ["IMM-2.3", "IMM-3.2"],
            ["5 years"],
        ),
    ]
    ans = Answerer(llm=_MockLLM("Please follow the protocol schedule."))
    for q, sids, facts in cases:
        secs = [by_id[s] for s in sids]
        out = ans.answer(q, secs)
        assert not out.insufficient
        assert out.source_ids == sids
        low = out.text.lower()
        assert any(f.lower() in low for f in facts), (q, out.text, facts)

    # Unsupported numbers and ungrounded facts remain rejected cleanly
    assert not grounded("Give 999 mg once (ANC-2.3).", [by_id["ANC-2.3"]])
    assert extractive("3rd ANC", [by_id["ANC-1.2"]], max_chars=360)
