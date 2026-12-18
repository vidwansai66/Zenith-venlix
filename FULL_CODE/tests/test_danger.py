import pytest

from ai.danger import check, validate_rules
from ai.danger_rules import RULES

POSITIVE = [
    # ESC-1.4
    ("kisan ko snakebite ho gaya hai khet me", "ESC-1.4"),
    ("ek aadmi behosh ho gaya hai", "ESC-1.4"),
    ("बच्चा बेहोश पड़ा है", "ESC-1.4"),
    # ESC-2.1
    ("Sita 8 mahine se pregnant hai, khoon aa raha hai", "ESC-2.1"),
    ("pregnant lady ko bleeding ho rahi hai", "ESC-2.1"),
    ("गर्भवती महिला को खून आ रहा है", "ESC-2.1"),
    # ESC-2.2 / ESC-5.1
    ("bukhar nahi hai lekin bachche ko jhatke aa rahe", "ESC-5.1"),
    ("pregnant woman ko fits aa rahe hai", "ESC-2.2"),
    ("बच्चे को झटके आ रहे हैं", "ESC-5.1"),
    # ESC-2.3
    ("pregnant woman BP 160/100", "ESC-2.3"),
    ("garbhvati mahila ka BP 150/90 hai", "ESC-2.3"),
    ("pregnant lady ko chehra suja hai aur dhundhla dikh raha", "ESC-2.3"),
    # ESC-2.4
    ("pregnant woman has fever 101 F", "ESC-2.4"),
    ("garbhvati ko bukhar 102 degree hai", "ESC-2.4"),
    # ESC-2.5
    ("pregnant woman Hb 6.2 g/dL", "ESC-2.5"),
    ("garbhvati bahut peeli dikh rahi aur saans phool rahi", "ESC-2.5"),
    # ESC-2.6 / ESC-2.7
    ("pregnant ko din bhar ulti ho rahi, paani bhi pet me nahi tik raha", "ESC-2.6"),
    ("pregnant lady ka pet me bachcha hil nahi raha hai", "ESC-2.7"),
    # ESC-3.1
    ("delivery ke baad khoon bahut beh raha hai", "ESC-3.1"),
    # ESC-4.1 / ESC-4.3 / ESC-4.4
    ("5 din ka newborn doodh nahi pee raha", "ESC-4.1"),
    ("navjat bachcha thanda lag raha hai", "ESC-4.3"),
    ("naya bachcha 1.5 kg ka paida hua", "ESC-4.4"),
    # ESC-5.2 / ESC-5.3 / ESC-5.4 / ESC-5.5 / ESC-5.6
    ("bachche ki pasli chal rahi hai", "ESC-5.2"),
    ("2 saal ke bachche ko tatti me khoon aa raha", "ESC-5.3"),
    ("bachche ko 15 din se dast lag rahe", "ESC-5.3"),
    ("child has fever for 9 days", "ESC-5.4"),
    ("bachche ke dono pairon me sujan hai", "ESC-5.5"),
    ("tike ke baad bachche ko jhatke aa gaye", "ESC-5.6"),
    # ESC-6.1 / ESC-6.2 / ESC-6.3 / ESC-6.4
    ("ek aadmi ko seene me dard aur pasina aa raha", "ESC-6.1"),
    ("aadmi ko ek taraf lakwa maar gaya hai", "ESC-6.2"),
    ("sugar patient behosh hai", "ESC-6.3"),
    ("aadmi ka BP 190/110 hai", "ESC-6.4"),
    # Unknown context still fires
    ("ek mahila ko khoon aa raha hai", "ESC-2.1"),
    # Stage A positive regressions
    ("bachche ko fits aa rahe hain", "ESC-5.1"),
    ("patient ko ek taraf lakwa ho gaya", "ESC-6.2"),
    ("pregnant woman has foul-smelling vaginal discharge", "ESC-2.8"),
    ("newborn is unconscious", "ESC-4.1"),
    ("child is lethargic and has sunken eyes", "ESC-5.3"),
    # Negated symptom + separate genuine danger sign in same sentence
    (
        "pregnant woman has no foul-smelling discharge lekin khoon aa raha hai",
        "ESC-2.1",
    ),
    ("sugar patient ko fits nahi hai lekin behosh pada hai", "ESC-6.3"),
    ("5 din ke navjat ko fits nahi hai lekin thanda lag raha hai", "ESC-4.3"),
    # ESC-6.2 follow-up positive regressions
    ("sudden loss of speech", "ESC-6.2"),
    ("bol nahi pa raha", "ESC-6.2"),
    ("bolna band ho gaya", "ESC-6.2"),
    ("sudden loss of vision", "ESC-6.2"),
    # Stage B1: ESC-5.3(a) all 6 combinations + mixed regressions
    ("bachcha sust hai aur kam pee raha hai", "ESC-5.3"),  # S1 + S3
    (
        "bachcha sust hai aur chamdi bahut dheere wapas aa rahi hai",
        "ESC-5.3",
    ),  # S1 + S4
    ("child has sunken eyes and is not able to drink", "ESC-5.3"),  # S2 + S3 (not able)
    (
        "child has sunken eyes and is drinking poorly",
        "ESC-5.3",
    ),  # S2 + S3 (drinking poorly)
    (
        "bachche ki aankhein dhansi hai, skin pinch goes back very slowly",
        "ESC-5.3",
    ),  # S2 + S4
    (
        "2 saal ka bachcha drinking poorly aur skin pinch longer than 2 seconds",
        "ESC-5.3",
    ),  # S3 + S4
    (
        "sunken eyes nahi hai lekin bachcha drinking poorly aur skin pinch longer than 2 seconds hai",
        "ESC-5.3",
    ),
    (
        "skin pinch normal hai lekin bachche ko aankhein dhansi aur drinking poorly hai",
        "ESC-5.3",
    ),
    (
        "bachche ko severe dehydration nahi hai lekin tatti me khoon aa raha hai",
        "ESC-5.3",
    ),
    # Stage B2: ESC-5.5 Pathway 1 (oedema of both feet)
    ("child has oedema of both feet", "ESC-5.5"),
    ("child has bilateral pitting oedema", "ESC-5.5"),
    ("both feet have swelling in child", "ESC-5.5"),
    ("swelling of both feet in child", "ESC-5.5"),
    ("bachche ke dono pairon mein sujan hai", "ESC-5.5"),
    ("bachche ke dono pair mein sujan hai", "ESC-5.5"),
    # Stage B2: ESC-5.5 Pathway 2 (MUAC < 11.5 cm + complication)
    ("child has MUAC 11.0 cm and failed the appetite test", "ESC-5.5"),
    ("child has MUAC 10.8 cm with continual irritability", "ESC-5.5"),
    ("child has MUAC 11.1 cm and poor appetite", "ESC-5.5"),
    ("child has MUAC 10.9 cm and visible severe wasting", "ESC-5.5"),
    ("child has MUAC 11.2 cm and severe palmar pallor", "ESC-5.5"),
    ("child has MUAC 10.5 cm and lethargy", "ESC-5.5"),
    ("child has MUAC 11.4 cm and breathing difficulty", "ESC-5.5"),
    ("child has MUAC 10.7 cm and signs of severe dehydration", "ESC-5.5"),
    (
        "child has MUAC 11.0 cm, poor appetite nahi hai lekin severe palmar pallor hai",
        "ESC-5.5",
    ),
    # Stage B2: ESC-5.5 Pathway 3 (infant under 6 months)
    ("four-month-old infant is visibly wasted", "ESC-5.5"),
    ("three-month-old infant has oedema", "ESC-5.5"),
    ("five-month-old infant is too weak to suckle", "ESC-5.5"),
    ("four-month-old infant has no oedema but is too weak to suckle", "ESC-5.5"),
    # Stage B2 follow-up: singular 'fit' and plural 'fits' convulsions still fire
    ("child had a fit", "ESC-5.1"),
    ("pregnant woman had a fit", "ESC-2.2"),
    ("child is having fits", "ESC-5.1"),
    # Stage B3: Labour, delivery, postpartum & maternal emergency rules
    ("pregnant woman has BP 150/90 and reduced urine", "ESC-2.3"),
    ("pregnant woman has high BP and reduced urine", "ESC-2.3"),
    ("pregnant woman has fever 38.5 C", "ESC-2.4"),
    ("delivery ke baad temperature 39 C aur bukhar hai", "ESC-2.4"),
    ("pregnant woman has water bag burst without labour pains", "ESC-2.8"),
    ("pregnant woman has leaking watery fluid at 34 weeks", "ESC-2.8"),
    ("pregnant woman has labour pain for 14 hours", "ESC-2.8"),
    ("pregnant woman has labour pain for more than 12 hours", "ESC-2.8"),
    ("pregnant woman has water bag burst for 20 hours", "ESC-2.8"),
    ("pregnant woman in labour with hand coming first", "ESC-2.8"),
    ("woman with twins is in labour", "ESC-2.8"),
    ("placenta not delivered within 30 minutes after delivery", "ESC-2.8"),
    ("bachche ke janam ke baad 40 minute ho gaye, aawal nahi nikla", "ESC-2.8"),
    ("after delivery pad soaked in 3 minutes", "ESC-3.1"),
    ("after delivery changing 7 pads in a day", "ESC-3.1"),
    ("delivery ke baad more than 5 pads badle", "ESC-3.1"),
    ("after delivery foul-smelling discharge with fever", "ESC-3.2"),
    ("postnatal woman had a fit", "ESC-3.3"),
    ("delivery ke baad mahila abnormal behaviour kar rahi hai", "ESC-3.3"),
    ("after delivery woman has breathlessness at rest", "ESC-3.4"),
    # Stage B3 final corrections: unspecified/partial water-bag rupture, fever, ESC-3.3 AND
    ("pregnant woman has water bag burst", "ESC-2.8"),
    ("paani ki thaili phat gayi hai", "ESC-2.8"),
    ("pregnant woman has water bag burst 2 hours ago with labour pains", "ESC-2.8"),
    ("pregnant woman has water bag burst 18 hours ago with labour pains", "ESC-2.8"),
    ("pregnant woman at 39 weeks has water bag burst 2 hours ago", "ESC-2.8"),
    ("pregnant woman at 39 weeks has water bag burst with labour pains", "ESC-2.8"),
    (
        "pregnant woman at 39 weeks has water bag burst 2 hours ago without labour pains",
        "ESC-2.8",
    ),
    (
        "pregnant woman at 36 weeks has water bag burst 2 hours ago with labour pains",
        "ESC-2.8",
    ),
    (
        "pregnant woman at 39 weeks has water bag burst 19 hours ago with labour pains",
        "ESC-2.8",
    ),
    ("postpartum woman has fever 38.5 C", "ESC-2.4"),
    ("delivery ke baad bukhar 101.5 F hai", "ESC-2.4"),
    ("after delivery severe headache with blurring of vision", "ESC-3.3"),
    ("delivery ke baad tez sir dard aur dhundhla dikh raha hai", "ESC-3.3"),
    # ESC-6.3(a) awake hypoglycaemia (<70 mg/dl or verbatim ESC-6.3 symptoms)
    ("diabetes patient has blood sugar 55 mg/dl, awake and able to swallow", "ESC-6.3"),
    ("Awake and able to swallow, glucose 55 mg/dl", "ESC-6.3"),
    ("diabetes patient with sweating and tremors, awake", "ESC-6.3"),
]

NEGATIVE = [
    "Sita pregnant hai, bleeding nahi hai, agla ANC kab hai?",
    "no bleeding, pregnant woman ka ANC kab hai",
    "pregnant woman BP 130/80, next check kab",
    "3rd ANC kab hota hai?",
    "bachche ko dast hai ORS kitna dena hai",
    "pregnant woman ko bukhar nahi hai, Hb 9 hai",
    "2 saal ke bachche ko 2 din se halka bukhar hai, khel raha hai",
    "baby movements are normal, garbhvati theek hai",
    "bachche ko kabhi kabhi ulti hoti hai par doodh pee raha hai",
    "newborn weight 1.9 kg, active hai, nehlana kab hai",
    "aadmi ka BP 150/90 hai, koi takleef nahi",
    "chest pain nahi hai, BP 130/80 hai",
    # Stage A negative regressions
    "aadmi ko lakwa nahi hai",
    "paralysis nahi hai",
    "one side weakness nahi hai",
    "5 din ke navjat ko fits nahi hai",
    "5 din ke navjat ko fits nahi hai, sust bhi nahi hai",
    "sugar patient ko fits nahi hai",
    "sugar patient ko behosh nahi hai",
    "pregnant woman has no foul-smelling discharge",
    "foul-smelling discharge nahi hai",
    "bachche ko severe dehydration nahi hai",
    "aankhein dhansi hai, skin pinch normal hai",
    # ESC-6.2 follow-up negative regressions
    "no loss of speech",
    "loss of speech nahi hai",
    "sudden loss of vision nahi hai",
    # Stage B1: ESC-5.3(a) negative regressions
    "severe dehydration ke kya lakshan hote hai?",
    "2 saal ke bachche ki aankhein dhansi hai",
    "2 saal ke bachche ko drinking poorly hai",
    "2 saal ke bachche ka skin pinch goes back very slowly",
    "aankhein dhansi hai, skin pinch goes back slowly",
    "sunken eyes nahi hai, skin pinch longer than 2 seconds",
    "sunken eyes nahi hai, child is drinking poorly",
    # Stage B2: ESC-5.5 negative and boundary regressions
    "child has swelling in one foot",
    "bachche ke ek pair me sujan hai",
    "dono pairon mein sujan kaise check karte hai",
    "how to check bilateral pitting oedema",
    "no oedema of both feet",
    "dono pairon mein sujan nahi hai",
    "child has MUAC 11.2 cm, active and alert",
    "child has MUAC 11.5 cm and poor appetite",
    "child has MUAC 12.2 cm and poor appetite",
    "child has MUAC 11.0 cm, poor appetite nahi hai",
    "What is MUAC tape and when is it used?",
    "MUAC ka matlab kya hota hai?",
    "six-month-old child is visibly wasted",
    "6-month-old infant has visible severe wasting",
    "2-year-old child is visibly wasted",
    "child is visibly wasted",
    "four-month-old infant has no oedema",
    # Stage B3: Labour, delivery, postpartum negative and boundary regressions
    "pregnant woman has reduced urine, BP 110/70",
    "pregnant woman has mild swelling of the feet with normal BP",
    "pregnant woman has fever 38.0 C",
    "pregnant woman has fever 100.4 F",
    "pregnant woman at 39 weeks has water bag burst 2 hours ago with labour pains",
    "pregnant woman has no leaking watery fluid at 34 weeks",
    "pregnant woman at 35 weeks asks when to take 3rd ANC",
    "pregnant woman has labour pain for 12 hours",
    "pregnant woman has no labour pain for 14 hours",
    "pregnant woman at 39 weeks has water bag burst 18 hours ago with labour pains",
    "pregnant woman at 37 weeks has water bag burst 10 hours ago with labour pains",
    "what is bursting of the water bag?",
    "after delivery fever 38.0 C",
    "after delivery fever 100.4 F",
    "after delivery severe headache",
    "after delivery blurring of vision",
    "diabetes patient has glucose 70 mg/dl",
    "diabetes patient has glucose 85 mg/dl",
    "meri saas 70 saal ki hai",
    "diabetes patient age 70 years",
    "diabetes patient has high blood sugar 250 mg/dl",
    "diabetes patient has high sugar and dizziness",
    "sugar patient ko sweating nahi hai",
    "pregnant woman with twins asks when to attend PMSMA",
    "multiple pregnancy at 28 weeks, check-up kab",
    "placenta delivered in 15 minutes after birth",
    "after delivery 10 minutes ago, placenta not delivered yet",
    "after delivery pad soaked in 20 minutes",
    "after delivery 5 pads changed in a day",
    "after delivery how many pads changed in a day?",
    "delivery ke baad heavy bleeding nahi hai",
    "postnatal woman taking IFA and calcium tablets",
]


@pytest.mark.parametrize("q,rid", POSITIVE)
def test_fires(q, rid):
    r = check(q)
    assert r.fired and rid in [h[0] for h in r.hits], (q, r)


@pytest.mark.parametrize("q", NEGATIVE)
def test_silent(q):
    r = check(q)
    assert not r.fired, (q, r)


ANAEMIA_NOT_BLEEDING = [
    "pregnant hai, khoon ki kami hai, Hb 9, iron kab se",
    "pregnant mahila ki khoon ki jaanch kab karni hai",
    "bachchon ke pairon me sujan kaise check karte hai",
]


@pytest.mark.parametrize("q", ANAEMIA_NOT_BLEEDING)
def test_unless_phrases(q):
    assert not check(q).fired, q


def test_bleeding_plus_anaemia_still_fires():
    assert check("pregnant hai, khoon ki kami hai aur ab khoon aa raha hai").fired


def test_esc53_per_sign_negation_and_no_double_counting():
    # S2 negated + S3 ('not able to drink') -> ESC-5.1 fires for inability to drink, NOT ESC-5.3
    r1 = check("sunken eyes nahi hai, child is not able to drink")
    ids1 = [h[0] for h in r1.hits]
    assert "ESC-5.3" not in ids1 and "ESC-5.1" in ids1, r1

    # Duplicate phrases within S3 alone must NOT count as two distinct ESC-5.3 signs
    r2 = check("child is not able to drink and drinking poorly")
    ids2 = [h[0] for h in r2.hits]
    assert "ESC-5.3" not in ids2 and "ESC-5.1" in ids2, r2

    # S2 + S3 ('drinking poorly') triggers ESC-5.3 without requiring ESC-5.1
    r3 = check("child has sunken eyes and is drinking poorly")
    ids3 = [h[0] for h in r3.hits]
    assert "ESC-5.3" in ids3 and "ESC-5.1" not in ids3, r3


def test_esc55_boundaries_and_specific_hits():
    # Strict < 11.5 cm boundary
    assert "ESC-5.5" in [h[0] for h in check("child has MUAC 11.4 cm and poor appetite").hits]
    assert not check("child has MUAC 11.5 cm and poor appetite").fired

    # Explicit < 6 months boundary (5-month-old triggers; 6-month-old and unspecified age do not)
    assert "ESC-5.5" in [h[0] for h in check("5-month-old infant is visibly wasted").hits]
    assert not check("6-month-old child is visibly wasted").fired
    assert not check("bachcha bahut dubla hai").fired

    # Mixed negated + valid complication with MUAC < 11.5 cm triggers ESC-5.5
    r = check("child has MUAC 11.0 cm, no poor appetite and has continual irritability")
    assert r.fired and "ESC-5.5" in [h[0] for h in r.hits] and r.negated, r


def test_feet_does_not_trigger_convulsion_rules():
    # 'feet' must not fold to 'fit' and trigger ESC-2.2 / ESC-5.1
    r_pos = check("child has oedema of both feet")
    ids_pos = [h[0] for h in r_pos.hits]
    assert ids_pos == ["ESC-5.5"], r_pos

    assert not check("no oedema of both feet").fired
    assert not check("dono pairon mein sujan nahi hai").fired


def test_stage_b3_labour_delivery_and_postpartum_boundaries():
    # Twins in labour fires ESC-2.8; twins negated as not in labour stays silent
    assert "ESC-2.8" in [h[0] for h in check("multiple pregnancy with labour pains").hits]
    assert not check("twins pregnancy, not in labour").fired

    # High BP with negated reduced urine still hits BP >=140/90 only, not reduced-urine pre-eclampsia
    r_bp = check("pregnant woman has BP 150/90, reduced urine nahi hai")
    assert [h[1] for h in r_bp.hits] == ["high BP in pregnancy (>=140/90)"], r_bp

    # Mixed negated labour symptom + valid emergency still fires the valid emergency
    r_mix = check("pregnant woman has no foul-smelling discharge lekin labour pain for 15 hours")
    assert r_mix.fired and "ESC-2.8" in [h[0] for h in r_mix.hits], r_mix


def test_structured_urgency_architecture():
    # No escalation -> fired False and urgency None
    r_none = check("3rd ANC kab hota hai?")
    assert not r_none.fired and r_none.urgency is None and not r_none.hit_urgencies, r_none

    # ESC-2.3 pregnancy BP alone -> SAME_DAY_MO
    r_preg_bp = check("pregnant woman BP 150/90")
    assert r_preg_bp.fired and r_preg_bp.urgency == "SAME_DAY_MO", r_preg_bp
    assert any(
        u == ("ESC-2.3", "high BP in pregnancy (>=140/90)", "SAME_DAY_MO", ["pregnant"])
        for u in r_preg_bp.hit_urgencies
    ), r_preg_bp

    # ESC-2.3 pregnancy BP + pre-eclampsia reduced urine -> IMMEDIATE_108 overrides SAME_DAY_MO
    r_preecl = check("pregnant woman has BP 150/90 and reduced urine")
    assert r_preecl.fired and r_preecl.urgency == "IMMEDIATE_108", r_preecl
    urg_set = {u[2] for u in r_preecl.hit_urgencies}
    assert urg_set == {"SAME_DAY_MO", "IMMEDIATE_108"}, r_preecl

    # ESC-6.4 asymptomatic BP >= 180/110 -> SAME_DAY_MO
    r_ncd_bp = check("aadmi ka BP 190/110 hai")
    assert r_ncd_bp.fired and r_ncd_bp.urgency == "SAME_DAY_MO", r_ncd_bp

    # ESC-6.4 BP + immediate emergency sign -> IMMEDIATE_108 overrides SAME_DAY_MO
    r_both = check("aadmi ka BP 190/110 hai aur seene me dard hai")
    assert r_both.fired and r_both.urgency == "IMMEDIATE_108", r_both
    assert {u[2] for u in r_both.hit_urgencies} == {"SAME_DAY_MO", "IMMEDIATE_108"}, r_both

    # Water bag unspecified -> IMMEDIATE_108
    r_wb = check("pregnant woman has water bag burst")
    assert r_wb.fired and r_wb.urgency == "IMMEDIATE_108", r_wb


def test_esc33_and_vs_esc23_or():
    # Postpartum ESC-3.3 requires BOTH severe headache AND blurring of vision
    assert not check("after delivery severe headache").fired
    assert not check("after delivery blurring of vision").fired
    r_pnc = check("after delivery severe headache with blurring of vision")
    assert r_pnc.fired and r_pnc.urgency == "IMMEDIATE_108" and "ESC-3.3" in [h[0] for h in r_pnc.hits], r_pnc

    # Pregnancy ESC-2.3 preserves separate OR signs
    assert "ESC-2.3" in [h[0] for h in check("pregnant woman has severe headache").hits]
    assert "ESC-2.3" in [h[0] for h in check("pregnant woman has blurring of vision").hits]


def test_esc63_urgency_and_mandatory_rule_validation():
    # ESC-6.3(a) awake/swallowing < 70 mg/dl -> SAME_DAY_MO
    r_55 = check("Awake and able to swallow, glucose 55 mg/dl")
    assert r_55.fired and r_55.urgency == "SAME_DAY_MO", r_55
    assert "ESC-6.3" in [h[0] for h in r_55.hits]

    # Exact 70 mg/dl, > 70 mg/dl, age 70 years, high sugar -> no ESC-6.3(a) match
    assert not check("diabetes patient has glucose 70 mg/dl").fired
    assert not check("diabetes patient has glucose 95 mg/dl").fired
    assert not check("70 saal ka sugar patient routine check").fired
    assert not check("diabetes patient has high sugar 260 mg/dl and sweating").fired

    # High sugar + confusion hits ESC-1.4 IMMEDIATE_108, NOT ESC-6.3(a) SAME_DAY_MO
    r_hi = check("diabetes patient has glucometer HI and confusion")
    assert r_hi.fired and r_hi.urgency == "IMMEDIATE_108"
    assert "ESC-6.3" not in [h[0] for h in r_hi.hits], r_hi

    # ESC-6.3(b) -> IMMEDIATE_108
    for q in (
        "sugar patient behosh hai",
        "sugar patient ko fits aa rahe hain",
        "diabetes patient does not improve after sugar",
    ):
        r_b = check(q)
        assert r_b.fired and r_b.urgency == "IMMEDIATE_108", (q, r_b)

    # Both ESC-6.3(a) and ESC-6.3(b) matched -> IMMEDIATE_108 precedes SAME_DAY_MO
    r_mix = check("diabetes patient has blood sugar 55 mg/dl, unconscious")
    assert r_mix.fired and r_mix.urgency == "IMMEDIATE_108", r_mix
    assert {u[2] for u in r_mix.hit_urgencies} == {"SAME_DAY_MO", "IMMEDIATE_108"}, r_mix

    r_mix2 = check("diabetes patient has glucose 55 mg/dl, does not improve after sugar")
    assert r_mix2.fired and r_mix2.urgency == "IMMEDIATE_108", r_mix2
    assert {u[2] for u in r_mix2.hit_urgencies} == {"SAME_DAY_MO", "IMMEDIATE_108"}, r_mix2

    # Startup validation requires explicit valid urgency on every rule
    validate_rules(RULES)
    base_rule = dict(RULES[0])
    missing_urg = {k: v for k, v in base_rule.items() if k != "urgency"}
    with pytest.raises(ValueError, match="urgency"):
        validate_rules([missing_urg])
    bad_urg = {**base_rule, "urgency": "ROUTINE"}
    with pytest.raises(ValueError, match="urgency"):
        validate_rules([bad_urg])


def test_marathi_child_context_isolates_esc51():
    r = check("2 varshachya mulala taap aahe, ani aata tyala jhatke yet aahet")
    assert r.fired and [h[0] for h in r.hits] == ["ESC-5.1"], r


def test_maternal_vs_child_and_generic_baby_context():
    # Explicit maternal context matches only maternal convulsions rule (ESC-2.2), not child/newborn.
    r_preg = check("pregnant woman ko jhatke aa rahe hai")
    assert r_preg.fired and r_preg.urgency == "IMMEDIATE_108"
    assert [h[0] for h in r_preg.hits] == ["ESC-2.2"], r_preg

    # Explicit newborn context matches newborn (ESC-4.1), not maternal.
    r_nb = check("5 din ke navjat ko jhatke aa rahe hai")
    assert r_nb.fired and r_nb.urgency == "IMMEDIATE_108"
    assert "ESC-4.1" in [h[0] for h in r_nb.hits] and "ESC-2.2" not in [h[0] for h in r_nb.hits], r_nb

    # Explicit child context matches child (ESC-5.1), not maternal.
    r_ch = check("2 saal ke bachche ko jhatke aa rahe hai")
    assert r_ch.fired and r_ch.urgency == "IMMEDIATE_108"
    assert [h[0] for h in r_ch.hits] == ["ESC-5.1"], r_ch

    # Ambiguous generic "baby" still escalates immediately with child/newborn hits preserved;
    # "baby" is not yet in CONTEXT, so all age-group convulsion rules fire in numeric order.
    r_amb = check("baby ko jhatke aa rahe hai")
    assert r_amb.fired and r_amb.urgency == "IMMEDIATE_108"
    ids = [h[0] for h in r_amb.hits]
    assert "ESC-4.1" in ids and "ESC-5.1" in ids, r_amb
