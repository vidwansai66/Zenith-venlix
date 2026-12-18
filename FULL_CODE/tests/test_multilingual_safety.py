"""Regression tests for Telugu/Tenglish clinical blood vs bleeding & clause negation (api/multilingual.py).

AI draft - requires human review: Telugu phrases must be reviewed by a native Telugu speaker
and expected escalations verified by an authorized clinical reviewer. Uses synthetic questions only.
"""

import pytest

from ai import danger
from api.multilingual import detect_language, expand_for_pipeline


def _fires(question: str) -> bool:
    lang = detect_language(question)
    return danger.check(expand_for_pipeline(question, lang)).fired


@pytest.mark.parametrize(
    "q",
    [
        "raktam ante enti",
        "రక్తం అంటే ఏమిటి",
        "రక్తం",
        "garbhini ki raktam test eppudu cheyali",
        "గర్భిణికి రక్త పరీక్ష ఎప్పుడు చేయాలి",
        "pillavadiki murcha ledu",
        "పిల్లవాడికి మూర్ఛ లేదు",
        "పిల్లవాడికి మూర్ఛ రావడం లేదు",
    ],
)
def test_non_danger_and_negated_telugu_do_not_escalate(q: str) -> None:
    assert not _fires(q)


@pytest.mark.parametrize(
    "q",
    [
        "garbhini ki raktam vastondi",
        "garbhiniki  raktam   vastondi",
        "గర్భిణికి రక్తం వస్తోంది",
        "గర్భిణి స్త్రీకి రక్తస్రావం అవుతోంది",
        "garbhini ki raktasravam avutondi",
        "jvaram ledu kani pillavadiki murcha vastondi",
        "pillavadiki jvaram ledu, murcha vastondi",
        "జ్వరం లేదు కానీ పిల్లవాడికి మూర్ఛ వస్తోంది",
    ],
)
def test_bleeding_and_multiclause_danger_escalate(q: str) -> None:
    assert _fires(q)


def test_english_and_hinglish_unchanged() -> None:
    for q in ["What is checked at ANC?", "3rd ANC check-up kab aur kaise hota hai?"]:
        assert expand_for_pipeline(q, detect_language(q)) == q


@pytest.mark.parametrize(
    ("q", "expected_lang"),
    [
        ("Bacche ko bukhar hai kya karna chahiye?", "hinglish"),
        ("bacha ko bukhar h kya kre", "hinglish"),
        ("ors kese banye", "hinglish"),
        ("sugar km h", "hinglish"),
        ("mother weak ho gyi", "hinglish"),
        ("bp badh gya h", "hinglish"),
        ("Baby ki fever undi em cheyali?", "tenglish"),
        ("pilalaki jwaram vachindi em cheyali", "tenglish"),
        ("garbhiniki bp ekkuva undi", "tenglish"),
        ("pillavadu abbayi leda ammayi ani check cheyacha", "tenglish"),
        ("పిల్లలకు జ్వరం ఉంది ఏం చేయాలి?", "telugu_script"),
        ("जन्म के बाद माँ का पहला दूध कब पिलाना चाहिए?", "hindi_script"),
        ("Baby has fever, what should I do?", "english"),
        ("What is checked at ANC?", "english"),
        ("pregnant lady ki bleeding avtundi", "tenglish"),
        ("blood test cheyala", "tenglish"),
        ("papa edustondi", "tenglish"),
        ("Abhay ki 105 fever undi", "tenglish"),
        ("baby ki fever", "tenglish"),
        ("baby ki 102 degree fever hai", "hinglish"),
        ("ek parivar delivery ke baad maayke chala gaya tha", "hinglish"),
    ],
)
def test_language_auto_detection_for_informal_queries(q: str, expected_lang: str) -> None:
    assert detect_language(q) == expected_lang


def test_preferred_language_followup_continuity() -> None:
    assert detect_language("102 temperature", preferred_language="tenglish") == "tenglish"
    assert detect_language("3 months old", preferred_language="hinglish") == "hinglish"
    assert detect_language("What is the normal BP?", preferred_language="tenglish") == "english"
    assert detect_language("baby ko bukhar hai", preferred_language="tenglish") == "hinglish"


def test_localized_clarification_and_pcpndt_have_no_english_leak() -> None:
    from api.multilingual import localize_reply

    clar = {
        "category": "CLARIFICATION_REQUIRED",
        "answer_text": "Please share the child's age: not given under 2 months...",
        "cited_section_ids": ["CHD-1.3"],
        "escalate": False,
        "refused": False,
    }
    hi_reply, _ = localize_reply(clar, "hinglish")
    assert "Please share the child's age" not in hi_reply
    assert "bachche ki umar" in hi_reply.lower()

    te_reply, _ = localize_reply(clar, "tenglish")
    assert "Please share the child's age" not in te_reply
    assert "bidda vayasu" in te_reply.lower()

    sex_det = {
        "category": "OUT_OF_SCOPE",
        "reason": "sex_determination",
        "answer_text": "Sex determination of the foetus is prohibited by law (PC-PNDT Act)...",
        "cited_section_ids": ["SCP-1.2"],
        "escalate": False,
        "refused": True,
    }
    hi_sex, _ = localize_reply(sex_det, "hinglish")
    assert "kanooni apradh" in hi_sex.lower()
    assert "Sex determination of the foetus" not in hi_sex
