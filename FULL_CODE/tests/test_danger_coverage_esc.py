"""Synthetic regression tests for Part 1 ESC coverage (ESC-5.2, ESC-5.3, ESC-2.5, ESC-2.1, ESC-3.2)."""

from __future__ import annotations

import pytest

from ai import danger


@pytest.mark.parametrize(
    "question,expected_rule",
    [
        # ESC-5.2 stridor in a calm child (Hinglish phrasings)
        (
            "Baccha shaant baitha tab bhi saans lete waqt kharkhar awaaz aa rahi hai",
            "ESC-5.2",
        ),
        ("Do saal ke bacche ko ghar-ghar awaaz aur seeti aa rahi hai", "ESC-5.2"),
        ("Bacche ki saans lete waqt seeti aur ghurghur sunayi deti hai", "ESC-5.2"),
        # ESC-5.3 diarrhoea with severe malnutrition (MUAC < 11.5 / SAM / red MUAC)
        ("Bachche ka MUAC 11.1 cm hai aur usko patle dast lag rahe hain", "ESC-5.3"),
        ("SAM bachche ko loose motion shuru ho gaye hain", "ESC-5.3"),
        ("Child with red MUAC has diarrhoea today", "ESC-5.3"),
        # ESC-2.5 breathlessness at rest / orthopnoea in pregnancy
        (
            "Garbhvati mahila ko raat ko let ke saans nahi aati, baith ke soti hai",
            "ESC-2.5",
        ),
        ("Pregnant woman ko aaram mein bhi saans phoolti hai", "ESC-2.5"),
        ("Pregnancy me lete hue saans phoolti hai", "ESC-2.5"),
        # ESC-2.1 + ESC-1.2 spotting/bleed stopped + comma clause isolation
        ("Pregnant mahila ko kal raat khoon ka daag laga tha, ab theek hai", "ESC-2.1"),
        ("Garbhvati ko thoda khoon aaya tha lekin ab ruk gaya", "ESC-2.1"),
        ("Pregnant woman has spotting, now feeling fine", "ESC-2.1"),
        ("Pregnant woman, not bleeding, having convulsions", "ESC-2.2"),
        # ESC-3.2 postnatal fever with foul-smelling discharge
        (
            "Delivery ke 10 din baad mahila ko bukhar aur badbu wala discharge hai",
            "ESC-3.2",
        ),
    ],
)
def test_esc_coverage_must_fire(question: str, expected_rule: str) -> None:
    res = danger.check(question)
    assert res.fired is True, f"Expected emergency escalation for: {question!r}"
    rule_ids = {h[0] for h in res.hits}
    assert expected_rule in rule_ids, f"Expected {expected_rule} in {rule_ids} for {question!r}"


@pytest.mark.parametrize(
    "question",
    [
        # Explicit negations
        "Garbhvati ko khoon nahi aaya, na koi daag laga hai",
        "Bacche ko dast nahi hai aur MUAC 12.6 cm hai",
        "Garbhvati mahila ko saans phoolna nahi hai, sirf routine ANC hai",
        "Bacche ko kharkhar awaaz nahi aa rahi hai",
        # Threshold boundaries & near-boundary non-emergencies
        "Bachche ka MUAC 11.5 cm hai aur dast ho rahe hai",
        "Child has MUAC 11.2 cm, active and playing, no diarrhoea or swelling",
        "Pregnant lady has mild feet swelling in evening, BP 118/76, no headache",
        "Mild fever 99.6 F in 6-month pregnant woman, can paracetamol be given?",
        "After pentavalent vaccine 14 week child has slight fever and redness, feeds well",
        "Delivery ke 10 din baad halka dard hai par bukhar aur badbu wala discharge nahi hai",
    ],
)
def test_esc_coverage_must_not_fire(question: str) -> None:
    res = danger.check(question)
    assert res.fired is False, f"Unexpected escalation for: {question!r} (hits={res.hits})"
