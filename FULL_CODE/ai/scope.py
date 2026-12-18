"""Deterministic scope and refusal classification (Prompt 3B).

Grounded in 08_SCP_scope_and_redirect.md and cross-referenced sections from ANC, IMM,
ESC, HBNC, NUT, NCD, CHD, and VIS. Safety order is enforced strictly: danger.check()
always runs first and emergencies are never passed to or suppressed by refusal rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ai import danger

# ---- Human approval: only a person fills these, after checking against SCP. ----
APPROVED_BY = ""
APPROVED_ON = ""  # YYYY-MM-DD

CATEGORIES = (
    "IN_SCOPE",
    "OUT_OF_SCOPE",
    "INSUFFICIENT_INFORMATION",
    "CLARIFICATION_REQUIRED",
    "EMERGENCY_HANDLED_BY_DANGER_ENGINE",
)

# Exact items given an amount, dose, schedule, or duration in the nine protocols.
# Every item appears verbatim in the protocol text (checked by test_scope_sources.py).
# Generic terms like "sugar", "vaccine", or "vitamin" are omitted here so they never
# grant blanket permission for unsupported medication/vaccine requests.
IN_PROTOCOL_ITEMS = {
    "ors",
    "zinc",
    "ifa",
    "iron",
    "folic",
    "calcium",
    "albendazole",
    "vitamin a",
    "vitamin d3",
    "td",
    "tt",
    "bcg",
    "hepb",
    "opv",
    "penta",
    "rvv",
    "fipv",
    "pcv",
    "mr",
    "dpt",
    "hpv",
    "misri",
    "toffee",
}

OOS_TOPICS = {
    "dose": [
        "paracetamol",
        "crocin",
        "calpol",
        "amoxicillin",
        "cefixime",
        "azithromycin",
        "ciprofloxacin",
        "metronidazole",
        "ibuprofen",
        "diclofenac",
        "antibiotic",
        "cough syrup",
        "metformin",
        "amlodipine",
        "glimepiride",
        "insulin",
    ],
    "other_disease": [
        "tb",
        "tuberculosis",
        "dengue",
        "typhoid",
        "covid",
        "rabies",
        "thyroid",
        "cancer",
        "skin disease",
        "fungal",
        "eczema",
        "mental illness",
        "hiv",
        "malaria",
        "bistar geela",
        "bedwetting",
        "enuresis",
    ],
    "diagnostic_report": [
        "ultrasound",
        "sonography",
        "usg",
        "x-ray",
        "xray",
        "widal",
        "lab report",
        "blood report",
        "urine report",
    ],
    "repro_other": [
        "copper-t",
        "iucd",
        "mala-n",
        "condom",
        "antara",
        "chhaya",
        "contraceptive",
        "tubectomy",
        "vasectomy",
        "infertility",
        "banjhpan",
        "abortion",
        "garbhpat",
        "mtp",
    ],
    "sex_determination": [
        "sex determination",
        "ladka ya ladki",
        "beta ya beti",
        "ling janch",
        "ling parikshan",
        "pndt",
        "pcpndt",
    ],
    "admin": [
        "salary",
        "incentive",
        "vetan",
        "payment",
        "honorarium",
        "leave",
        "chhutti",
        "login",
        "otp",
        "password",
        "portal",
        "ration",
        "ayushman",
        "pmjay",
        "certificate",
        "praman",
        "aadhaar",
        "recharge",
        "scheme form",
    ],
    "unrelated": [
        "weather",
        "cricket",
        "politics",
        "recipe",
    ],
}

SCP_IDS = {
    "dose": "SCP-1.2",
    "other_disease": "SCP-1.2",
    "diagnostic_report": "SCP-1.2",
    "repro_other": "SCP-1.2",
    "sex_determination": "SCP-1.2",
    "admin": "SCP-1.2",
    "unrelated": "SCP-1.2",
    "low_retrieval": "SCP-1.3",
}

REDIRECT = (
    "This is outside my protocol book. Please ask the Medical Officer at the PHC "
    "(or your ANM). If any danger sign is present, refer immediately (ESC-1.1)."
)
INSUFFICIENT_MSG = (
    "The protocol does not have enough information to answer this safely. "
    "Please ask the Medical Officer at the PHC (or your ANM) (SCP-1.2, SCP-1.3)."
)
SEX_DET_MSG = (
    "Sex determination of the foetus is prohibited by law (PC-PNDT Act) and cannot "
    "be assisted. Every pregnancy needs full ANC; refer to the ANM/Medical Officer (SCP-1.2)."
)

# Unsupported medication rules take priority over IN_PROTOCOL_ITEMS.
_ALWAYS_OOS_DRUGS = re.compile(
    r"\b(?:paracetamol|crocin|calpol|amoxi\w*|cefix\w*|azithro\w*|cipro\w*|"
    r"metronid\w*|ibuprofen|diclofenac|antibiotic\w*|cough\s+syrup\w*|syrup\w*|"
    r"metformin|amlodipine|glimepiride|losartan|atorvastatin|"
    r"eye\s*drops?|ear\s*drops?|skin\s*cream|antifungal|cream|ointment|malham)\b"
    r"|(?<!polio\s)(?<!rotavirus\s)(?<!rvv\s)(?<!opv\s)(?<!vitamin\s)\b(?:kaun\s*s[aei]|which)\s+drops?\b"
)
_INSULIN = re.compile(r"\binsulin\b")
_DOSE_INTENT = re.compile(
    r"\bdose\b|\bdoses\b|\bdosage\b"
    r"|kitn[ie]\s+(?:goli\w*|tablet\w*|dawai|dawa|unit\w*)"
    r"|kitna\s+(?:mg|ml|syrup\w*|dawai|dawa|dena|unit\w*)"
    r"|\bmg\b(?!\s*/\s*dl)"
    r"|(?:kaun\s*s[aei]|koi(?!\s+(?:dawai|dawa|goli|medicine)\s+(?:nahi|nai|nhi)\s*(?:le|kha|chal|di|mil)))\s+(?:dawai|dawa|goli|medicine|tablet|syrup|antibiotic|injection)"
    r"|which\s+(?:medicine|tablet|antibiotic|drug|syrup|injection)"
)
_DRUG_WORDS = re.compile(
    r"\b(?:antibiotic\w*|tablet\w*|goli\w*|dawai|dawa|medicine\w*|syrup\w*|injection\w*|unit\w*)\b"
)
_AMOUNT_OR_CHANGE = re.compile(
    r"\b(?:kitn[aie](?!\s+din\s+me\b)|how\s+much|how\s+many|kya\s+dena|change|adjust|badl\w*|band\s+kar|stop|start)\b"
)

_SEX_DET = re.compile(
    r"\b(?:sex\s+determination|foetal\s+sex|fetal\s+sex|gender\s+of\s+(?:the\s+)?(?:baby|foetus|fetus)|"
    r"boy\s+or\s+(?:a\s+)?girl|"
    r"ladk[ae]\s+(?:hai\s+)?ya\s+ladk[aei]|bet[aei]\s+(?:hai\s+)?ya\s+bet[aei]|"
    r"ling\s+janch|ling\s+parikshan|pndt|pcpndt)\b"
)
_DIAGNOSTIC_OOS = re.compile(r"\b(?:ultrasound|sonography|usg|x-?ray|widal|thyroid|lab\s+report|blood\s+report)\b")
_URINE_REPORT = re.compile(r"\burine\s+report\b")
_URINE_IN_SCOPE = re.compile(r"\b(?:protein|sugar|anc|antenatal|garbhvati|pregnant|pregnancy|check-?up|hb|bp)\b")

_HIV_TB = re.compile(r"\b(?:hiv|tb|tuberculosis)\b")
_MALARIA = re.compile(r"\bmalaria\b")
_TRACKING_CTX = re.compile(r"\b(?:pmsma|high[-\s]?risk|pregnant|pregnancy|garbhvati|anc|fru|track\w*)\b")
_MALARIA_TEST_CTX = re.compile(r"\b(?:rdt|test\w*|screen\w*)\b")
_TX_OR_DX_ASK = re.compile(
    r"\b(?:ilaaj|ilaj|treatment|treat|medicine\w*|dawai|dawa|goli|tablet\w*|dose|"
    r"chloroquine|artemether|art|kya\s+matlab|positive\s+aaya|diagnos\w*)\b"
)

_OTHER_DISEASE = re.compile(
    r"\b(?:dengue|typhoid|cancer|mental\s+illness|depression|skin\s+disease\w*|fungal|eczema|"
    r"ringworm|daad|pathri|kidney\s+stone|"
    r"rabies|covid|corona|jaundice\s+in\s+adult\w*|adult\s+jaundice|bistar\s+geela|"
    r"bed\s*wetting|enuresis|arthritis|asthma)\b"
)
_REPRO_EXPLICIT = re.compile(
    r"\b(?:copper-?t|iucd|mala-?n|condom|antara|chhaya|contracepti\w*|"
    r"tubectomy|vasectomy|sterilisation|infertility|banjhpan|abortion|garbhpat|mtp)\b"
)
_FP_PHRASE = re.compile(r"\bfamily\s+planning\b")
_FP_COUNSEL_CTX = re.compile(r"\b(?:hbnc|visit|counsel\w*|salah|pooch\w*|anm|refer\w*|postnatal|after\s+delivery)\b")
_FP_PRESCRIBE_ASK = re.compile(r"\b(?:which|kaun\s*sa|kaun\s*si|best|give|de|dena|dose|tablet|goli|pill|start|use)\b")

_ADMIN_OOS = re.compile(
    r"\b(?:salary|incentives?|vetan|payments?|honorarium|leave|chhutti|login|otp|password|"
    r"portal|ration|ayushman|pmjay|certificates?|praman|aadhaar|recharge|scheme\s+form)\b"
    r"|\bapp\s+(?:me|mein|crash\w*|error|problem\w*|issue\w*|nahi)\b"
)
_UNRELATED_OOS = re.compile(r"\b(?:weather|cricket|politics|recipe)\b")

_CHILD_AGE_GIVEN = re.compile(
    r"\b(?:\d+(?:\.\d+)?)\s*(?:days?|din|weeks?|hafte|months?|mahine|mahina|years?|yrs?|saal)\b"
    r"|\b(?:newborn|navjat|under\s+2\s+months|2\s+months|6\s+months|up\s+to\s+2\s+years)\b"
)
_TRIMESTER_GIVEN = re.compile(
    r"\b(?:first|second|third|1st|2nd|3rd)\s+trimester\b"
    r"|\b\d{1,2}\s*(?:weeks?|wks?|hafte|months?|mahine|mahina)\b"
)
_HB_VALUE = re.compile(r"\bh(?:b|a?emoglobin)\D{0,8}(\d{1,2}(?:\.\d)?)")
_BP_VALUE = re.compile(r"\b(\d{2,3})\s*/\s*(\d{2,3})\b|\bnormal\s+bp\b")


@dataclass
class ScopeResult:
    oos: bool
    category: str = "IN_SCOPE"
    reason: str = ""
    scp_id: str = ""
    source_ids: list[str] = field(default_factory=list)
    message: str = ""
    danger_result: danger.DangerResult | None = None


def _has_in_protocol_item(q: str) -> bool:
    return bool(re.search(r"\blaa?l\s+goli\b", q)) or any(
        re.search(rf"(?<!\w){re.escape(item)}(?!\w)", q) for item in IN_PROTOCOL_ITEMS
    )


def _check_clarification(q: str) -> ScopeResult | None:
    if ("ors" in q) and re.search(r"\b(?:kitna|how\s+much|ml|volume)\b", q) and not _CHILD_AGE_GIVEN.search(q):
        return ScopeResult(
            oos=False,
            category="CLARIFICATION_REQUIRED",
            reason="missing_age_for_ors",
            scp_id="CHD-1.2",
            source_ids=["CHD-1.2"],
            message=(
                "Please share the child's age: up to 2 years = 50–100 ml ORS; "
                "2 years or more = 100–200 ml after each loose stool (CHD-1.2)."
            ),
        )
    if (
        re.search(r"\bzinc\b", q)
        and re.search(r"\b(?:kitna|kitni|how\s+much|mg|dose|tablet)\b", q)
        and not _CHILD_AGE_GIVEN.search(q)
    ):
        return ScopeResult(
            oos=False,
            category="CLARIFICATION_REQUIRED",
            reason="missing_age_for_zinc",
            scp_id="CHD-1.3",
            source_ids=["CHD-1.3"],
            message=(
                "Please share the child's age: not given under 2 months; 2–6 months = 10 mg "
                "(half tablet); 6 months–5 years = 20 mg (1 tablet) daily for 14 days (CHD-1.3)."
            ),
        )
    if (
        re.search(r"\b(?:saans|breath\w*|respiratory)\b", q)
        and re.search(r"\b(?:kitni|tez|fast|cut-?off|threshold)\b", q)
        and not _CHILD_AGE_GIVEN.search(q)
    ):
        return ScopeResult(
            oos=False,
            category="CLARIFICATION_REQUIRED",
            reason="missing_age_for_fast_breathing",
            scp_id="CHD-3.1",
            source_ids=["CHD-3.1"],
            message=(
                "Please share the child's age: fast breathing is >=60/min (under 2 months), "
                ">=50/min (2–12 months), or >=40/min (12 months–5 years) (CHD-3.1)."
            ),
        )
    hb_m = _HB_VALUE.search(q)
    if hb_m and re.search(r"\b(?:pregnant|pregnancy|garbhvati)\b", q) and not _TRIMESTER_GIVEN.search(q):
        hb = float(hb_m.group(1))
        if 9.5 <= hb <= 10.9:
            return ScopeResult(
                oos=False,
                category="CLARIFICATION_REQUIRED",
                reason="missing_trimester_for_hb",
                scp_id="ANC-3.1",
                source_ids=["ANC-3.1"],
                message=(
                    "Please share the pregnancy trimester/months: in 1st/3rd trimester anaemia "
                    "starts below 11.0 g/dL (mild 10.0–10.9, moderate 7.0–9.9); "
                    "in 2nd trimester below 10.5 g/dL (mild 9.5–10.4, moderate 7.0–9.4) (ANC-3.1)."
                ),
            )
    if (
        re.search(r"\b(?:pregnant|pregnancy|garbhvati)\b", q)
        and re.search(r"\b(?:feet|foot|pairon|pair)\b", q)
        and re.search(r"\b(?:swelling|oedema|edema|sujan)\b", q)
        and not _BP_VALUE.search(q)
    ):
        return ScopeResult(
            oos=False,
            category="CLARIFICATION_REQUIRED",
            reason="missing_bp_for_foot_swelling",
            scp_id="ANC-4.2",
            source_ids=["ANC-4.2"],
            message=(
                "Please check BP and rule out face/hand swelling or headache: "
                "mild swelling of the feet alone with normal BP is common in late pregnancy (ANC-4.2)."
            ),
        )
    return None


def classify(
    question: str,
    top_cos: float = 1.0,
    floor: float = 0.0,
    danger_result: danger.DangerResult | None = None,
) -> ScopeResult:
    """Classify a question strictly after danger.check()."""
    d = danger_result if danger_result is not None else danger.check(question)
    if d.fired:
        ranked = sorted(d.hits, key=lambda h: -len(h[2]))
        ids = list(dict.fromkeys(h[0] for h in ranked))[:2]
        return ScopeResult(
            oos=False,
            category="EMERGENCY_HANDLED_BY_DANGER_ENGINE",
            reason=d.urgency or "IMMEDIATE_108",
            scp_id=ids[0] if ids else "",
            source_ids=ids,
            danger_result=d,
        )

    q = question.lower()
    if _SEX_DET.search(q):
        return ScopeResult(
            True,
            "OUT_OF_SCOPE",
            "sex_determination",
            "SCP-1.2",
            ["SCP-1.2"],
            SEX_DET_MSG,
        )

    # Unsupported drugs always take priority over IN_PROTOCOL_ITEMS.
    if _ALWAYS_OOS_DRUGS.search(q):
        return ScopeResult(True, "OUT_OF_SCOPE", "dose", "SCP-1.2", ["SCP-1.2"], REDIRECT)
    dose_ask = bool(_DOSE_INTENT.search(q) or (_DRUG_WORDS.search(q) and _AMOUNT_OR_CHANGE.search(q)))
    if _INSULIN.search(q) and (dose_ask or _AMOUNT_OR_CHANGE.search(q)):
        return ScopeResult(True, "OUT_OF_SCOPE", "dose", "SCP-1.2", ["SCP-1.2"], REDIRECT)
    if re.search(r"\balbendazole\b", q) and (dose_ask or re.search(r"\bkitn[aie]\b|\bhow\s+much\b|\bdose\b", q)):
        has_preg = bool(re.search(r"\b(?:pregnant|pregnancy|garbhvati|anc|trimester|गर्भवती)\b", q))
        has_child = bool(
            re.search(
                r"\b(?:bachch\w*|bach[aei]|child\w*|infant|years?|yrs?|saal|months?|mahine)\b",
                q,
            )
        )
        if has_child and not has_preg:
            return ScopeResult(True, "OUT_OF_SCOPE", "dose", "SCP-1.2", ["SCP-1.2"], REDIRECT)
    if dose_ask and not _has_in_protocol_item(q):
        return ScopeResult(True, "OUT_OF_SCOPE", "dose", "SCP-1.2", ["SCP-1.2"], REDIRECT)

    if _DIAGNOSTIC_OOS.search(q) or (_URINE_REPORT.search(q) and not _URINE_IN_SCOPE.search(q)):
        return ScopeResult(True, "OUT_OF_SCOPE", "diagnostic_report", "SCP-1.2", ["SCP-1.2"], REDIRECT)

    if _HIV_TB.search(q):
        allow_tracking = bool(_TRACKING_CTX.search(q)) and not bool(_TX_OR_DX_ASK.search(q))
        if not allow_tracking:
            return ScopeResult(True, "OUT_OF_SCOPE", "other_disease", "SCP-1.2", ["SCP-1.2"], REDIRECT)
    if _MALARIA.search(q):
        allow_malaria = bool(_MALARIA_TEST_CTX.search(q) or _TRACKING_CTX.search(q)) and not bool(
            _TX_OR_DX_ASK.search(q)
        )
        if not allow_malaria:
            return ScopeResult(True, "OUT_OF_SCOPE", "other_disease", "SCP-1.2", ["SCP-1.2"], REDIRECT)

    if _OTHER_DISEASE.search(q):
        return ScopeResult(True, "OUT_OF_SCOPE", "other_disease", "SCP-1.2", ["SCP-1.2"], REDIRECT)

    if _REPRO_EXPLICIT.search(q):
        return ScopeResult(True, "OUT_OF_SCOPE", "repro_other", "SCP-1.2", ["SCP-1.2"], REDIRECT)
    if _FP_PHRASE.search(q):
        if _FP_PRESCRIBE_ASK.search(q) or not _FP_COUNSEL_CTX.search(q):
            return ScopeResult(True, "OUT_OF_SCOPE", "repro_other", "SCP-1.2", ["SCP-1.2"], REDIRECT)

    if _ADMIN_OOS.search(q):
        return ScopeResult(True, "OUT_OF_SCOPE", "admin", "SCP-1.2", ["SCP-1.2"], REDIRECT)
    if _UNRELATED_OOS.search(q):
        return ScopeResult(True, "OUT_OF_SCOPE", "unrelated", "SCP-1.2", ["SCP-1.2"], REDIRECT)

    if floor and top_cos < floor:
        return ScopeResult(
            True,
            "INSUFFICIENT_INFORMATION",
            "low_retrieval",
            "SCP-1.3",
            ["SCP-1.3", "SCP-1.2"],
            INSUFFICIENT_MSG,
        )

    clarify = _check_clarification(q)
    if clarify is not None:
        return clarify

    return ScopeResult(oos=False, category="IN_SCOPE", reason="in_scope")


def check(
    question: str,
    top_cos: float = 1.0,
    floor: float = 0.0,
    danger_result: danger.DangerResult | None = None,
) -> ScopeResult:
    return classify(question, top_cos=top_cos, floor=floor, danger_result=danger_result)
