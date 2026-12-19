"""Export verified offline protocol excerpts, danger signs, and multilingual quiz items.

Reads:
- FULL_CODE/index/sections.json
- FULL_CODE/rules_bundle.json
- FULL_CODE/api/multilingual_sections.py (SECTION_SUMMARIES, read-only)
- FULL_CODE/frontend/src/features/fieldContent/quiz_translations.csv
- data/protocols/09_VIS_daily_visit_list_rules.md (via data_engine.vis_parser when present)

Writes:
- FULL_CODE/frontend/src/features/fieldContent/fieldContent.json

Run from FULL_CODE/:
    python -m scripts.export_field_content
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

FULL_CODE_DIR = Path(__file__).resolve().parent.parent
if str(FULL_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(FULL_CODE_DIR))

from api.multilingual_sections import SECTION_SUMMARIES  # noqa: E402
from config import VIS_PROTOCOL_PATH  # noqa: E402

SECTIONS_JSON_PATH = FULL_CODE_DIR / "index" / "sections.json"
RULES_BUNDLE_PATH = FULL_CODE_DIR / "rules_bundle.json"
FIELD_CONTENT_DIR = FULL_CODE_DIR / "frontend" / "src" / "features" / "fieldContent"
TRANSLATIONS_CSV_PATH = FIELD_CONTENT_DIR / "quiz_translations.csv"
OUTPUT_JSON_PATH = FIELD_CONTENT_DIR / "fieldContent.json"

LANGUAGES: Tuple[str, ...] = ("en", "hi", "hinglish", "te", "tenglish")
SUMMARY_KEY_BY_LANG: Dict[str, str] = {
    "hi": "hindi_script",
    "hinglish": "hinglish",
    "te": "telugu_script",
    "tenglish": "tenglish",
}

DANGER_OPTIONS: Dict[str, List[str]] = {
    "en": ["Refer immediately – call 108", "Refer to the Medical Officer the same day"],
    "hi": ["तुरंत रेफर करें – 108 पर कॉल करें", "उसी दिन Medical Officer (MO) को रेफर करें"],
    "hinglish": ["Turant refer karein – 108 par call karein", "Usi din Medical Officer (MO) ko refer karein"],
    "te": ["వెంటనే రిఫర్ చేయండి – 108 కు కాల్ చేయండి", "అదే రోజు Medical Officer (MO) కు రిఫర్ చేయండి"],
    "tenglish": ["Ventane refer cheyandi – 108 ku call cheyandi", "Ade roju Medical Officer (MO) ku refer cheyandi"],
}

SCHEDULE_QUESTION_TEMPLATES: Dict[str, str] = {
    "en": "When is {item} due?",
    "hi": "{item} कब देय है?",
    "hinglish": "{item} kab due hai?",
    "te": "{item} ఎప్పుడు బాకీ ఉంటుంది?",
    "tenglish": "{item} eppudu due?",
}

VACCINE_AGE_LABELS: Dict[int, Dict[str, str]] = {
    0: {
        "en": "0 days (at birth)",
        "hi": "0 दिन (जन्म के समय)",
        "hinglish": "0 din (janm ke samay)",
        "te": "0 రోజులు (పుట్టినప్పుడు)",
        "tenglish": "0 rojulu (puttinappudu)",
    },
    42: {
        "en": "42 days (6 weeks)",
        "hi": "42 दिन (6 सप्ताह)",
        "hinglish": "42 din (6 hafte)",
        "te": "42 రోజులు (6 వారాలు)",
        "tenglish": "42 rojulu (6 varalu)",
    },
    70: {
        "en": "70 days (10 weeks)",
        "hi": "70 दिन (10 सप्ताह)",
        "hinglish": "70 din (10 hafte)",
        "te": "70 రోజులు (10 వారాలు)",
        "tenglish": "70 rojulu (10 varalu)",
    },
    98: {
        "en": "98 days (14 weeks)",
        "hi": "98 दिन (14 सप्ताह)",
        "hinglish": "98 din (14 hafte)",
        "te": "98 రోజులు (14 వారాలు)",
        "tenglish": "98 rojulu (14 varalu)",
    },
    276: {
        "en": "276 days (9 months)",
        "hi": "276 दिन (9 महीने)",
        "hinglish": "276 din (9 mahine)",
        "te": "276 రోజులు (9 నెలలు)",
        "tenglish": "276 rojulu (9 nelalu)",
    },
    490: {
        "en": "490 days (16 months)",
        "hi": "490 दिन (16 महीने)",
        "hinglish": "490 din (16 mahine)",
        "te": "490 రోజులు (16 నెలలు)",
        "tenglish": "490 rojulu (16 nelalu)",
    },
    1827: {
        "en": "1827 days (5 years)",
        "hi": "1827 दिन (5 वर्ष)",
        "hinglish": "1827 din (5 saal)",
        "te": "1827 రోజులు (5 సంవత్సరాలు)",
        "tenglish": "1827 rojulu (5 samvatsaralu)",
    },
}

ANC_WINDOW_LABELS: Dict[str, Dict[str, str]] = {
    "ANC-1": {
        "en": "0–84 days since LMP (within 12 weeks)",
        "hi": "LMP से 0–84 दिन (12 सप्ताह के भीतर)",
        "hinglish": "LMP se 0–84 din (12 hafte ke andar)",
        "te": "LMP నుండి 0–84 రోజులు (12 వారాల లోపు)",
        "tenglish": "LMP nundi 0–84 rojulu (12 varala lopu)",
    },
    "ANC-2": {
        "en": "98–182 days since LMP (14–26 weeks)",
        "hi": "LMP से 98–182 दिन (14–26 सप्ताह)",
        "hinglish": "LMP se 98–182 din (14–26 hafte)",
        "te": "LMP నుండి 98–182 రోజులు (14–26 వారాలు)",
        "tenglish": "LMP nundi 98–182 rojulu (14–26 varalu)",
    },
    "ANC-3": {
        "en": "196–238 days since LMP (28–34 weeks)",
        "hi": "LMP से 196–238 दिन (28–34 सप्ताह)",
        "hinglish": "LMP se 196–238 din (28–34 hafte)",
        "te": "LMP నుండి 196–238 రోజులు (28–34 వారాలు)",
        "tenglish": "LMP nundi 196–238 rojulu (28–34 varalu)",
    },
    "ANC-4": {
        "en": "252–280 days since LMP (36 weeks to term)",
        "hi": "LMP से 252–280 दिन (36 सप्ताह से प्रसव तक)",
        "hinglish": "LMP se 252–280 din (36 hafte se term tak)",
        "te": "LMP నుండి 252–280 రోజులు (36 వారాల నుండి ప్రసవం వరకు)",
        "tenglish": "LMP nundi 252–280 rojulu (36 varala nundi term varaku)",
    },
}

TD_TIMING_LABELS: Dict[str, Dict[str, str]] = {
    "Td-1": {
        "en": "Early in pregnancy (at registration)",
        "hi": "गर्भावस्था की शुरुआत में (पंजीकरण पर)",
        "hinglish": "Garbhavastha ki shuruat mein (registration par)",
        "te": "గర్భధారణ ప్రారంభంలో (నమోదు సమయంలో)",
        "tenglish": "Garbhadharana prarambhamlo (registration appudu)",
    },
    "Td-2": {
        "en": "4 weeks after Td-1",
        "hi": "Td-1 के 4 सप्ताह बाद",
        "hinglish": "Td-1 ke 4 hafte baad",
        "te": "Td-1 తర్వాత 4 వారాలకు",
        "tenglish": "Td-1 taruvata 4 varalaku",
    },
    "Td-BST": {
        "en": "1 booster dose if 2 TT/Td doses received within 3 years",
        "hi": "पिछले 3 वर्ष में 2 TT/Td खुराक मिली हों तो 1 बूस्टर",
        "hinglish": "Pichhle 3 saal mein 2 TT/Td khurak mili ho to 1 booster",
        "te": "గత 3 సంవత్సరాలు లో 2 TT/Td డోసులు ఉంటే 1 బూస్టర్",
        "tenglish": "Gatha 3 samvatsaralu lo 2 TT/Td doses unte 1 booster",
    },
}

HBNC_SCHEDULE_LABELS: Dict[str, Dict[str, str]] = {
    "home": {
        "en": "Days 1, 3, 7, 14, 21, 28, 42",
        "hi": "1, 3, 7, 14, 21, 28, 42 दिन",
        "hinglish": "1, 3, 7, 14, 21, 28, 42 din",
        "te": "1, 3, 7, 14, 21, 28, 42 రోజులు",
        "tenglish": "1, 3, 7, 14, 21, 28, 42 rojulu",
    },
    "institution": {
        "en": "Days 3, 7, 14, 21, 28, 42",
        "hi": "3, 7, 14, 21, 28, 42 दिन",
        "hinglish": "3, 7, 14, 21, 28, 42 din",
        "te": "3, 7, 14, 21, 28, 42 రోజులు",
        "tenglish": "3, 7, 14, 21, 28, 42 rojulu",
    },
    "alt_a": {
        "en": "Days 7, 14, 21, 28, 42",
        "hi": "7, 14, 21, 28, 42 दिन",
        "hinglish": "7, 14, 21, 28, 42 din",
        "te": "7, 14, 21, 28, 42 రోజులు",
        "tenglish": "7, 14, 21, 28, 42 rojulu",
    },
    "alt_b": {
        "en": "Days 1, 7, 21, 42",
        "hi": "1, 7, 21, 42 दिन",
        "hinglish": "1, 7, 21, 42 din",
        "te": "1, 7, 21, 42 రోజులు",
        "tenglish": "1, 7, 21, 42 rojulu",
    },
}


def find_verbatim_span(sec_text: str, quote: str) -> str:
    """Return the exact verbatim substring of sec_text matching quote (preserving bold markers)."""
    if quote in sec_text:
        return quote
    clean_q = quote.replace("**", "")
    raw_indices: List[int] = []
    idx = 0
    while idx < len(sec_text):
        if sec_text[idx : idx + 2] == "**":
            idx += 2
            continue
        raw_indices.append(idx)
        idx += 1
    stripped = "".join(sec_text[pos] for pos in raw_indices)
    pos = stripped.find(clean_q)
    if pos == -1:
        raise ValueError(f"Quote not found in section text: {quote!r}")
    start_raw = raw_indices[pos]
    if start_raw >= 2 and sec_text[start_raw - 2 : start_raw] == "**":
        start_raw -= 2
    end_raw = raw_indices[pos + len(clean_q) - 1] + 1
    if sec_text[end_raw : end_raw + 2] == "**":
        end_raw += 2
    span = sec_text[start_raw:end_raw]
    assert span in sec_text
    return span


def _verify_excerpt(sections_by_id: Dict[str, Dict[str, Any]], section_id: str, text: str) -> Dict[str, str]:
    """Verify section_id exists and text is a verbatim substring of sections.json[section_id]."""
    if section_id not in sections_by_id:
        raise KeyError(f"Unknown section_id: {section_id}")
    sec_text = sections_by_id[section_id]["text"]
    if text not in sec_text:
        raise ValueError(f"Non-verbatim excerpt for {section_id}: {text!r}")
    return {"section_id": section_id, "text": text}


def _build_brief_map(sections_by_id: Dict[str, Dict[str, Any]]) -> Dict[str, List[Dict[str, str]]]:
    """Build verified due_item -> checklist excerpts map anchored in sections.json."""
    v = lambda sid, txt: _verify_excerpt(sections_by_id, sid, txt)  # noqa: E731

    anc_common = [
        v(
            "ANC-1.4",
            "At each check-up the ANM checks: **weight**, **blood pressure (BP)**, **haemoglobin (Hb)**, "
            "**urine for protein and sugar**, and does an abdominal examination for growth of the baby.",
        ),
        v(
            "ANC-2.2",
            "- **One Red IFA tablet daily for 180 days**, starting from the **second trimester** of pregnancy. "
            "Each tablet contains **60 mg elemental iron + 500 mcg folic acid**.",
        ),
        v(
            "ANC-2.3",
            "- **Twice a day** (total **1 g calcium per day**), starting from **14 weeks of pregnancy** "
            "up to **6 months after delivery**.",
        ),
        v(
            "ANC-2.4",
            "- Give it **after the first trimester**, preferably during the second trimester. "
            "**Do not give in the first trimester.**",
        ),
        v(
            "ANC-4.1",
            "- Hypertension in pregnancy = systolic BP **140 mmHg or more** and/or diastolic BP "
            "**90 mmHg or more** (confirmed on two readings at least 4 hours apart by the ANM/MO).",
        ),
    ]
    anc_timing = {
        "ANC-1": [v("ANC-1.2", "| 1st | Within 12 weeks (as soon as pregnancy is suspected) |")] + anc_common,
        "ANC-2": [v("ANC-1.2", "| 2nd | Between 14 and 26 weeks |")] + anc_common,
        "ANC-3": [v("ANC-1.2", "| 3rd | Between 28 and 34 weeks |")] + anc_common,
        "ANC-4": [v("ANC-1.2", "| 4th | Between 36 weeks and term |")] + anc_common,
        "ANC-*": [
            v(
                "ANC-1.2",
                "If a check-up is missed, bring the woman for her next check-up as soon as possible; "
                "do not wait for the next window.",
            )
        ]
        + anc_common,
    }

    hbnc_checks = [
        v("HBNC-1.1", "- At every visit check both the **baby** (HBNC-1.3) and the **mother** (HBNC-3)."),
        v(
            "HBNC-1.3",
            "Feeding (is the baby sucking well?), cry, activity (is the baby limp?), breathing rate "
            "(count for one full minute) and chest indrawing, temperature, umbilical cord (pus, redness, "
            "bleeding), skin (pustules), eyes, jaundice (yellow skin, palms, soles), stools and vomiting, "
            "weight. Any danger sign → refer immediately (ESC-4).",
        ),
        v(
            "HBNC-2.1",
            "- **Exclusive breastfeeding for 6 months**: only breast milk — no water, honey, ghutti, "
            "animal milk or anything else.",
        ),
        v(
            "HBNC-2.2",
            "- **Do not bathe the baby for the first 48 hours.** Do not bathe a low birth weight baby "
            "until its weight is 2000 g; clean with a soft, warm, wet cloth instead.",
        ),
        v(
            "HBNC-2.3",
            "- **Do not apply anything on the cord** (no oil, ash, cow dung, powder or ointment). "
            "Keep the cord and umbilicus clean and dry.",
        ),
        v(
            "HBNC-3.1",
            "- At each visit ask about bleeding (how many pads changed in a day), fever, "
            "foul-smelling discharge, pain, breast problems, fits or abnormal talk. "
            "Danger signs → refer immediately (ESC-3).",
        ),
        v(
            "HBNC-3.1",
            "- Continue **one Red IFA tablet daily for 180 days** after delivery and **calcium (two tablets "
            "a day) up to 6 months** after delivery (ANC-2.2, ANC-2.3).",
        ),
    ]

    imm_after_care = [
        v("IMM-1.1", "- After any vaccine, the child (or woman) should **wait 30 minutes** at the session site."),
        v(
            "IMM-3.1",
            "- Pain, swelling or redness at the injection site, and fever, can occur in about 10% of "
            "children (with DPT-containing vaccines in up to half of children). They settle on their own; "
            "a cold cloth on the injection site helps. Any medicine is as advised by the ANM/MO.",
        ),
        v(
            "IMM-3.1",
            "- **Exception:** in a baby **under 2 months** (e.g. after the 6-week vaccines), "
            "any fever is a danger sign — follow ESC-4.3.",
        ),
    ]

    imm_birth = [
        v("IMM-2.1", "| BCG | At birth or as early as possible | till one year of age |"),
        v("IMM-2.1", "| Hepatitis B birth dose (HepB-0) | At birth | within 24 hours of birth |"),
        v("IMM-2.1", "| OPV-0 (oral polio, zero dose) | At birth | within the first 15 days |"),
    ] + imm_after_care
    imm_6_14w = [
        v("IMM-2.2", "| 6 weeks | OPV-1, Penta-1, RVV-1, fIPV-1, PCV-1 |"),
        v("IMM-2.2", "| 10 weeks | OPV-2, Penta-2, RVV-2 |"),
        v("IMM-2.2", "| 14 weeks | OPV-3, Penta-3, RVV-3, fIPV-2, PCV-2 |"),
    ] + imm_after_care
    imm_9_12m = [
        v(
            "IMM-2.3",
            "- **MR-1** (measles-rubella) at **9 completed months** to 12 months; can be given till 5 years of age.",
        ),
        v(
            "IMM-2.3",
            "- **PCV booster (PCV-B)** at 9–12 months (if delayed, completed before 2 years of age — see IMM-2.2).",
        ),
    ] + imm_after_care
    imm_16_24m = [
        v(
            "IMM-2.4",
            "- **MR-2**, **DPT booster-1 (DPT-B1)**, **OPV booster (OPV-B)**; JE-2 only in endemic districts.",
        ),
        v(
            "IMM-2.4",
            "- Give the OPV/DPT booster at least **6 months after OPV-3/Penta-3**. "
            "DPT boosters can be given till **7 years of age**.",
        ),
    ] + imm_after_care
    imm_older = [v("IMM-2.5", "- **DPT booster-2 (DPT-B2)** at **5–6 years**.")] + imm_after_care

    td_items = [
        v("IMM-4.1", "| Td-1 | Early in pregnancy (at registration) |"),
        v("IMM-4.1", "| Td-2 | 4 weeks after Td-1 |"),
        v(
            "IMM-4.1",
            "| Td-Booster | If she received 2 TT/Td doses in a pregnancy within the last 3 years "
            "— then give only one booster dose |",
        ),
        v("IMM-4.1", "- Give Td-2 or the booster preferably before 36 weeks of pregnancy."),
    ]

    brief_map: Dict[str, List[Dict[str, str]]] = {
        **anc_timing,
        "HBNC-D*": hbnc_checks,
        "HBNC-D1": hbnc_checks,
        "HBNC-D3": hbnc_checks,
        "HBNC-D7": hbnc_checks,
        "HBNC-D14": hbnc_checks,
        "HBNC-D21": hbnc_checks,
        "HBNC-D28": hbnc_checks,
        "HBNC-D42": hbnc_checks,
        "BCG": imm_birth,
        "HepB-0": imm_birth,
        "OPV-0": imm_birth,
        "OPV-1": imm_6_14w,
        "OPV-2": imm_6_14w,
        "OPV-3": imm_6_14w,
        "Penta-1": imm_6_14w,
        "Penta-2": imm_6_14w,
        "Penta-3": imm_6_14w,
        "RVV-1": imm_6_14w,
        "RVV-2": imm_6_14w,
        "RVV-3": imm_6_14w,
        "fIPV-1": imm_6_14w,
        "fIPV-2": imm_6_14w,
        "PCV-1": imm_6_14w,
        "PCV-2": imm_6_14w,
        "MR-1": imm_9_12m,
        "fIPV-3": [
            v(
                "IMM-2.3",
                "- **fIPV-3** (third fractional IPV dose) at **9 months**, given together with MR-1 "
                "(added to the schedule from 1 January 2023; children who received MR-1 by 31 December 2022 "
                "are not called again for fIPV-3).",
            )
        ]
        + imm_after_care,
        "PCV-B": imm_9_12m,
        "MR-2": imm_16_24m,
        "OPV-B": imm_16_24m,
        "DPT-B1": imm_16_24m,
        "DPT-B2": imm_older,
        "Td-*": td_items,
        "Td-1": td_items,
        "Td-2": td_items,
        "Td-BST": td_items,
        "MUAC-check": [
            v(
                "NUT-1.1",
                "- Screen **all children 6–59 months** with the MUAC tape (mid-upper arm circumference) "
                "and look for **bilateral pitting oedema** (oedema of both feet).",
            ),
            v(
                "NUT-1.1",
                "- MUAC is used only for children **6 months or older**. "
                "Infants under 6 months are not measured with MUAC (see NUT-2.4).",
            ),
            v(
                "NUT-1.2",
                "| Severe acute malnutrition (SAM) | **below 11.5 cm**, or **oedema of both feet** at any MUAC | red |",
            ),
            v("NUT-1.2", "| Moderate acute malnutrition (MAM) | **11.5–12.4 cm** | yellow |"),
            v("NUT-1.2", "| No acute malnutrition | **12.5 cm or more** | green |"),
        ],
        "BP-followup": [
            v(
                "NCD-2.1",
                "- The ASHA visits every known hypertension/diabetes patient **every month** to check that "
                "medicines are being taken, support diet and lifestyle change, and encourage the patient "
                "to get **BP and blood sugar measured every month**.",
            ),
            v(
                "NCD-2.1",
                "- If BP is still **140/90 or more**, or sugar stays high, the condition is not controlled "
                "→ refer to the Medical Officer for review. Exception: if BP is **180/110 or more**, "
                "this is an escalation — refer the same day (ESC-6.4).",
            ),
            v(
                "NCD-2.2",
                "- Patients must **not stop their medicines** on their own, "
                "even when they feel well or the reading is normal.",
            ),
        ],
        "Sugar-followup": [
            v(
                "NCD-2.1",
                "- The ASHA visits every known hypertension/diabetes patient **every month** to check that "
                "medicines are being taken, support diet and lifestyle change, and encourage the patient "
                "to get **BP and blood sugar measured every month**.",
            ),
            v("NCD-2.3", "- Low blood sugar (hypoglycaemia) = **below 70 mg/dl**."),
            v(
                "NCD-2.3",
                "- Action: give **sugar, misri or a toffee** at once if the person is awake. Advise diabetes "
                "patients to always carry sugar, misri or toffee. Unconscious, fits or not improving "
                "→ refer immediately (ESC-6.3).",
            ),
        ],
        "HRP-followup": [
            v(
                "ANC-5.1",
                "Make sure these women attend PMSMA (ANC-1.3) and plan delivery at a facility that can manage them.",
            ),
            v(
                "ANC-1.3",
                "Under Pradhan Mantri Surakshit Matritva Abhiyan (PMSMA), a check-up by a doctor/specialist "
                "is held at government health facilities on the **9th of every month**, "
                "for women in the **second or third trimester**.",
            ),
            v(
                "ANC-4.1",
                "- A pregnant woman with BP 140/90 or more is a **high-risk pregnancy**: refer her to the "
                "Medical Officer the same day; do not wait for the next ANC check-up (ESC-2.3).",
            ),
            v(
                "ANC-3.2",
                "- **Severe anaemia (Hb below 7 g/dL):** refer the pregnant woman to a higher facility "
                "(FRU/District Hospital) — this is a danger sign (ESC-2.5).",
            ),
        ],
    }
    return brief_map


def _build_danger_signs_by_group(sections_by_id: Dict[str, Dict[str, Any]]) -> Dict[str, List[Dict[str, str]]]:
    """Build verbatim ESC bullet excerpts grouped by patient cohort."""
    v = lambda sid, txt: _verify_excerpt(sections_by_id, sid, txt)  # noqa: E731
    return {
        "pregnant": [
            v(
                "ESC-2.1",
                "**Any bleeding from the vagina during pregnancy** (first, second or third trimester), "
                "and excessive bleeding during delivery.",
            ),
            v(
                "ESC-2.2",
                "**Convulsions (fits / jhatke)** or loss of consciousness in a pregnant woman (possible eclampsia).",
            ),
            v("ESC-2.3", "- **BP 140/90 or more** in a pregnant woman (ANC-4.1)."),
            v(
                "ESC-2.3",
                "- **Severe headache, blurring of vision**, or **swelling of the face and hands / "
                "swelling all over the body**, or reduced urine with high BP — signs of pre-eclampsia.",
            ),
            v(
                "ESC-2.4",
                "**High fever during pregnancy or within one month of delivery** "
                "— temperature **more than 38 °C** (100.4 °F).",
            ),
            v(
                "ESC-2.5",
                "- **Hb below 7 g/dL** (severe anaemia), or **severe pallor with or without breathlessness**.",
            ),
            v("ESC-2.5", "- **Fast or difficult breathing**, or breathlessness at rest."),
            v(
                "ESC-2.6",
                "**Continuous severe abdominal pain**, or **excessive vomiting** — unable to take anything by mouth.",
            ),
            v(
                "ESC-2.7",
                "**Decreased or absent foetal movements** "
                "(the baby in the womb is moving less than usual or not at all).",
            ),
            v(
                "ESC-2.8",
                "- **Bursting of the water bag** (leaking watery fluid) **without labour pains**, or before 37 weeks.",
            ),
        ],
        "postnatal": [
            v(
                "ESC-3.1",
                "**Heavy bleeding**: a pad is soaked in **less than 5 minutes**, "
                "or **more than 5 pads** are changed in a day.",
            ),
            v(
                "ESC-3.2",
                "**High fever within one month of delivery** (temperature more than 38 °C), "
                "or **foul-smelling discharge with fever**.",
            ),
            v(
                "ESC-3.3",
                "**Fits**, speaking or behaving abnormally, loss of consciousness, "
                "or severe headache with blurring of vision.",
            ),
            v(
                "ESC-3.4",
                "After delivery (up to 42 days): **fast or difficult breathing** or **breathlessness at rest**, "
                "**severe pallor** (severe anaemia), or **continuous severe abdominal pain**.",
            ),
        ],
        "newborn": [
            v("ESC-4.1", "- **Feeding less or stopped / unable to suck** at the breast."),
            v("ESC-4.1", "- **Cry weak or stopped.**"),
            v("ESC-4.1", "- **All limbs limp**, or the baby is **lethargic or unconscious**."),
            v("ESC-4.1", "- **Convulsions (fits).**"),
            v("ESC-4.2", "- Breathing **60 per minute or more** (count for one full minute)."),
            v("ESC-4.2", "- **Chest indrawing**, difficulty in breathing, or blue tongue and lips."),
            v(
                "ESC-4.3",
                "- Baby has fever: feels hot, or temperature **more than 99 °F (37.2 °C)** "
                "on the HBNC thermometer check.",
            ),
            v("ESC-4.3", "- Baby is **cold to touch**, or temperature **below 95.9 °F (35.5 °C)**."),
            v("ESC-4.4", "- **Pus or redness of the umbilicus**, or bleeding from the cord."),
            v("ESC-4.4", "- **Weight less than 1.8 kg** (refer to SNCU)."),
        ],
        "child_under_5": [
            v("ESC-5.1", "- **Not able to drink or breastfeed.**"),
            v("ESC-5.1", "- **Vomits everything.**"),
            v("ESC-5.1", "- **Convulsions (fits)** now or during this illness."),
            v(
                "ESC-5.2",
                "Cough or difficult breathing **with fast breathing** (**50 per minute or more** at 2–12 months; "
                "**40 per minute or more** at 12 months–5 years), **chest indrawing**, or **stridor** "
                "(harsh noise on breathing in) in a calm child.",
            ),
            v(
                "ESC-5.3",
                "- **Severe dehydration** — two of: lethargic or unconscious; sunken eyes; "
                "not able to drink or drinking poorly; skin pinch goes back very slowly (longer than 2 seconds).",
            ),
            v("ESC-5.3", "- **Blood in the stools.**"),
            v("ESC-5.4", "- **Fever every day for more than 7 days.**"),
            v(
                "ESC-5.5",
                "Refer immediately to the **NRC** if a child has **oedema of both feet**, or SAM (MUAC below 11.5 cm)",
            ),
            v(
                "ESC-5.6",
                "**Convulsions**, breathing difficulty or swelling of the face, the child becoming "
                "**limp or unresponsive**, or persistent screaming after a vaccine.",
            ),
            v("ESC-5.7", "**Severe palmar pallor** (palms very pale/white) in a child — possible severe anaemia."),
        ],
        "ncd_adult": [
            v(
                "ESC-6.1",
                "**Any pain, pressure or tightness in the centre of the chest**, especially with sweating, "
                "shortness of breath, nausea, or pain spreading to the jaw, neck, arms, shoulders or back, "
                "or unconsciousness → refer immediately to the CHC/hospital (call 108).",
            ),
            v(
                "ESC-6.2",
                "**Sudden weakness, paralysis or numbness of the face, arm or leg on one side**, "
                "**loss of speech or difficulty speaking**, sudden dimness or loss of vision, "
                "sudden dizziness, unsteadiness or falls, or a sudden severe headache or loss of consciousness "
                "→ refer immediately.",
            ),
            v(
                "ESC-6.3",
                "A diabetes patient with sweating, tremors, confusion, fast heartbeat, dizziness or blurred "
                "vision may have low sugar (**below 70 mg/dl**). If awake and able to swallow, give **sugar, "
                "misri or a toffee at once** (first aid, ESC-1.3), then send the person to the Medical Officer "
                "the same day",
            ),
            v(
                "ESC-6.3",
                "If the person is **unconscious, having fits, or does not improve** after the sugar, "
                "refer immediately (call 108).",
            ),
            v(
                "ESC-6.4",
                "**BP 180/110 or more** (systolic 180 or more, or diastolic 110 or more), even without any "
                "complaint, is an escalation: refer the person to the Medical Officer the same day",
            ),
        ],
    }


def _build_thresholds(sections_by_id: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    """Build verbatim protocol thresholds used next to member last readings."""
    v = lambda sid, txt: _verify_excerpt(sections_by_id, sid, txt)  # noqa: E731
    return {
        "bp_pregnancy": v("ESC-2.3", "**BP 140/90 or more** in a pregnant woman (ANC-4.1)."),
        "hb_pregnancy_severe": v(
            "ESC-2.5", "**Hb below 7 g/dL** (severe anaemia), or **severe pallor with or without breathlessness**."
        ),
        "hb_pregnancy_moderate": v(
            "ANC-3.2",
            "**Mild or moderate anaemia:** treatment as advised by the ANM/MO is **2 Red IFA tablets daily "
            "for 1 month**, then re-test Hb.",
        ),
        "muac_sam": v(
            "NUT-1.2",
            "| Severe acute malnutrition (SAM) | **below 11.5 cm**, or **oedema of both feet** at any MUAC | red |",
        ),
        "muac_mam": v("NUT-1.2", "| Moderate acute malnutrition (MAM) | **11.5–12.4 cm** | yellow |"),
        "bp_ncd_high": v(
            "NCD-2.1",
            "If BP is still **140/90 or more**, or sugar stays high, the condition is not controlled "
            "→ refer to the Medical Officer for review.",
        ),
        "bp_ncd_severe": v(
            "ESC-6.4",
            "**BP 180/110 or more** (systolic 180 or more, or diastolic 110 or more), even without any "
            "complaint, is an escalation: refer the person to the Medical Officer the same day",
        ),
        "sugar_low": v("NCD-2.3", "Low blood sugar (hypoglycaemia) = **below 70 mg/dl**."),
        "sugar_high": v(
            "NCD-1.3",
            "A random blood sugar by glucostrip of **140 mg/dl or more** is a suspected diabetes case "
            "→ refer to the **Medical Officer** for confirmation.",
        ),
    }


def _topic_for_rule_section(section_id: str) -> str:
    """Assign quiz topic bucket based on rule ESC section."""
    if section_id.startswith("ESC-2.") and section_id != "ESC-2.8":
        return "pregnancy"
    if section_id == "ESC-2.8" or section_id.startswith("ESC-3."):
        return "delivery"
    if section_id.startswith("ESC-4."):
        return "newborn"
    if section_id.startswith("ESC-5."):
        return "child"
    return "ncd"


def _summary_map(section_id: str, en_text: str) -> Dict[str, str]:
    """Return all 5 language explanations using SECTION_SUMMARIES with English fallback."""
    entry = SECTION_SUMMARIES.get(section_id, {})
    return {
        "en": en_text,
        "hi": entry.get("hindi_script") or en_text,
        "hinglish": entry.get("hinglish") or en_text,
        "te": entry.get("telugu_script") or en_text,
        "tenglish": entry.get("tenglish") or en_text,
    }


def _load_stem_translations() -> Dict[str, Dict[str, str]]:
    """Read quiz_translations.csv keyed by item_id."""
    if not TRANSLATIONS_CSV_PATH.exists():
        raise FileNotFoundError(f"Missing translations CSV: {TRANSLATIONS_CSV_PATH}")
    out: Dict[str, Dict[str, str]] = {}
    with TRANSLATIONS_CSV_PATH.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out[row["item_id"]] = dict(row)
    return out


def _get_vis_tables(sections_by_id: Dict[str, Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return ANC rules and Vaccine rules using data_engine.vis_parser when data/protocols exists."""
    if VIS_PROTOCOL_PATH.exists():
        from data_engine.vis_parser import parse_vis_protocol

        vis = parse_vis_protocol()
        anc_rows = [
            {"item": r.item, "opens": r.opens_days_since_lmp, "closes": r.closes_days_since_lmp} for r in vis.anc_rules
        ]
        vax_rows = [{"item": r.item, "due_days": r.due_from_age_days} for r in vis.vaccine_rules]
        return anc_rows, vax_rows

    # Deterministic fallback parsing directly from sections.json tables (no invented data)
    anc_rows = []
    for line in sections_by_id["VIS-2.1"]["text"].splitlines():
        if line.startswith("| ANC-"):
            parts = [p.strip() for p in line.strip("|").split("|")]
            anc_rows.append({"item": parts[0], "opens": int(parts[1]), "closes": int(parts[2])})
    vax_rows = []
    for line in sections_by_id["VIS-3.1"]["text"].splitlines():
        if line.startswith("| ") and not line.startswith("| Item") and not line.startswith("|---"):
            parts = [p.strip() for p in line.strip("|").split("|")]
            if parts[1].isdigit():
                vax_rows.append({"item": parts[0], "due_days": int(parts[1])})
    return anc_rows, vax_rows


def _build_quiz_items(sections_by_id: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build deterministic multilingual danger-triage and schedule quiz items."""
    rules_bundle = json.loads(RULES_BUNDLE_PATH.read_text(encoding="utf-8"))
    translations = _load_stem_translations()
    items: List[Dict[str, Any]] = []

    # 1) Danger triage: one quiz item per ESC rule in rules_bundle.json
    for idx, rule in enumerate(rules_bundle["rules"], start=1):
        item_id = f"ESC-R{idx:02d}"
        sec_id = str(rule["id"])
        tr = translations.get(item_id)
        if tr is None or tr["section_id"] != sec_id:
            raise ValueError(f"Translation row missing or section mismatch for {item_id} ({sec_id})")
        verbatim_quote = find_verbatim_span(sections_by_id[sec_id]["text"], str(rule["quote"]))
        en_stem = tr["en"].strip()
        stems = {lang: (tr.get(lang, "").strip() or en_stem) for lang in LANGUAGES}
        urgency = str(rule["urgency"])
        answer_index = 0 if urgency == "IMMEDIATE_108" else 1
        items.append(
            {
                "id": item_id,
                "topic": _topic_for_rule_section(sec_id),
                "section_id": sec_id,
                "stem": stems,
                "options": DANGER_OPTIONS,
                "answer_index": answer_index,
                "explanation": _summary_map(sec_id, verbatim_quote),
                "translation_status": tr.get("status", "ai_assisted_pending_review"),
            }
        )

    # 2) Schedule questions from parsed VIS / IMM tables
    anc_rows, vax_rows = _get_vis_tables(sections_by_id)

    anc_items = [r["item"] for r in anc_rows]
    for a_idx, r in enumerate(anc_rows):
        item_code = r["item"]
        row_excerpt = f"| {item_code} | {r['opens']} | {r['closes']} |"
        _verify_excerpt(sections_by_id, "VIS-2.1", row_excerpt)
        ordered_keys = [item_code] + [other for other in anc_items if other != item_code]
        ans_idx = a_idx % len(ordered_keys)
        if ans_idx != 0:
            ordered_keys[0], ordered_keys[ans_idx] = ordered_keys[ans_idx], ordered_keys[0]
        items.append(
            {
                "id": f"VIS-{item_code}",
                "topic": "schedule",
                "section_id": "VIS-2.1",
                "stem": {lang: SCHEDULE_QUESTION_TEMPLATES[lang].format(item=item_code) for lang in LANGUAGES},
                "options": {lang: [ANC_WINDOW_LABELS[k][lang] for k in ordered_keys] for lang in LANGUAGES},
                "answer_index": ans_idx,
                "explanation": _summary_map("VIS-2.1", row_excerpt),
                "translation_status": "ai_assisted_pending_review",
            }
        )

    td_specs = [
        ("Td-1", "| Td-1 | Early in pregnancy (at registration) |"),
        ("Td-2", "| Td-2 | 4 weeks after Td-1 |"),
        (
            "Td-Booster",
            "| Td-Booster | If she received 2 TT/Td doses in a pregnancy within the last 3 years "
            "— then give only one booster dose |",
        ),
    ]
    td_map_keys = {"Td-1": "Td-1", "Td-2": "Td-2", "Td-Booster": "Td-BST"}
    td_keys = ["Td-1", "Td-2", "Td-BST"]
    for t_idx, (td_code, row_excerpt) in enumerate(td_specs):
        _verify_excerpt(sections_by_id, "IMM-4.1", row_excerpt)
        mapped = td_map_keys[td_code]
        ordered = [mapped] + [k for k in td_keys if k != mapped]
        ans_idx = t_idx % len(ordered)
        if ans_idx != 0:
            ordered[0], ordered[ans_idx] = ordered[ans_idx], ordered[0]
        items.append(
            {
                "id": f"VIS-{mapped}",
                "topic": "schedule",
                "section_id": "IMM-4.1",
                "stem": {lang: SCHEDULE_QUESTION_TEMPLATES[lang].format(item=mapped) for lang in LANGUAGES},
                "options": {lang: [TD_TIMING_LABELS[k][lang] for k in ordered] for lang in LANGUAGES},
                "answer_index": ans_idx,
                "explanation": _summary_map("IMM-4.1", row_excerpt),
                "translation_status": "ai_assisted_pending_review",
            }
        )

    all_due_days = sorted({r["due_days"] for r in vax_rows})
    vis3_lines = sections_by_id["VIS-3.1"]["text"].splitlines()
    for v_idx, r in enumerate(vax_rows):
        vax_code = r["item"]
        due_days = r["due_days"]
        if due_days not in VACCINE_AGE_LABELS:
            raise ValueError(f"Unsupported vaccine age window {due_days} for {vax_code}")
        row_excerpt = next((ln for ln in vis3_lines if ln.startswith(f"| {vax_code} |")), "")
        _verify_excerpt(sections_by_id, "VIS-3.1", row_excerpt)
        other_days = [d for d in all_due_days if d != due_days]
        # Deterministically pick 3 distinct distractor windows from the same table
        rotated = other_days[v_idx % len(other_days) :] + other_days[: v_idx % len(other_days)]
        distractors = rotated[:3]
        ordered_days = [due_days] + distractors
        # Deterministic answer rotation so the correct answer is not always index 0
        ans_idx = v_idx % len(ordered_days)
        if ans_idx != 0:
            ordered_days[0], ordered_days[ans_idx] = ordered_days[ans_idx], ordered_days[0]
        items.append(
            {
                "id": f"VIS-VAX-{vax_code}",
                "topic": "schedule",
                "section_id": "VIS-3.1",
                "stem": {lang: SCHEDULE_QUESTION_TEMPLATES[lang].format(item=vax_code) for lang in LANGUAGES},
                "options": {lang: [VACCINE_AGE_LABELS[d][lang] for d in ordered_days] for lang in LANGUAGES},
                "answer_index": ans_idx,
                "explanation": _summary_map("VIS-3.1", row_excerpt),
                "translation_status": "ai_assisted_pending_review",
            }
        )

    hbnc_specs = [
        (
            "VIS-HBNC-HOME",
            "HBNC (home delivery)",
            "home",
            "| home | 1,3,7,14,21,28,42 |",
            ["home", "institution", "alt_a", "alt_b"],
            0,
        ),
        (
            "VIS-HBNC-INST",
            "HBNC (institution delivery)",
            "institution",
            "| institution | 3,7,14,21,28,42 |",
            ["home", "institution", "alt_a", "alt_b"],
            1,
        ),
    ]
    for qid, label, _kind, row_excerpt, key_order, ans_idx in hbnc_specs:
        _verify_excerpt(sections_by_id, "VIS-4.1", row_excerpt)
        items.append(
            {
                "id": qid,
                "topic": "schedule",
                "section_id": "VIS-4.1",
                "stem": {lang: SCHEDULE_QUESTION_TEMPLATES[lang].format(item=label) for lang in LANGUAGES},
                "options": {lang: [HBNC_SCHEDULE_LABELS[k][lang] for k in key_order] for lang in LANGUAGES},
                "answer_index": ans_idx,
                "explanation": _summary_map("VIS-4.1", row_excerpt),
                "translation_status": "ai_assisted_pending_review",
            }
        )

    return items


def build_field_content() -> Dict[str, Any]:
    """Assemble and validate the complete offline fieldContent payload."""
    sections = json.loads(SECTIONS_JSON_PATH.read_text(encoding="utf-8"))
    sections_by_id: Dict[str, Dict[str, Any]] = {str(s["id"]): s for s in sections}
    return {
        "schemaVersion": 1,
        "statusLabel": "Protocol excerpts – draft, pending clinician review",
        "translationLabel": "AI-assisted translation – pending native-speaker and clinician review",
        "languages": list(LANGUAGES),
        "briefMap": _build_brief_map(sections_by_id),
        "dangerSignsByGroup": _build_danger_signs_by_group(sections_by_id),
        "thresholds": _build_thresholds(sections_by_id),
        "quizItems": _build_quiz_items(sections_by_id),
    }


def main(output_path: Optional[Path] = None) -> Path:
    target = output_path or OUTPUT_JSON_PATH
    payload = build_field_content()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"Exported {target} "
        f"(briefMap={len(payload['briefMap'])}, "
        f"dangerGroups={len(payload['dangerSignsByGroup'])}, "
        f"quizItems={len(payload['quizItems'])})"
    )
    return target


if __name__ == "__main__":
    main()
