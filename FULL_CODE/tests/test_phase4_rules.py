"""Phase 4 tests: exhaustive VIS rule unit tests, boundary dates, priorities, and full-register run."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from config import DATA_DIR, TODAY, VIS_PROTOCOL_PATH
from data_engine.cleaner import ParsedBP
from data_engine.rules import evaluate_member, evaluate_register
from data_engine.vis_parser import parse_vis_protocol
from data_engine.visit_list import compare_against_dev_truth, run_visit_pipeline


@pytest.fixture(scope="module")
def vis_spec():
    if not VIS_PROTOCOL_PATH.is_file():
        pytest.skip(f"Requires local VIS protocol file not tracked in git: {VIS_PROTOCOL_PATH}")
    return parse_vis_protocol(strict=True)


def make_member(**overrides) -> pd.Series:
    """Create a minimal cleaned member row with blank defaults (no invented clinical data)."""
    base = {
        "member_id": "M-TEST",
        "household_id": "HH-TEST",
        "village": "Amrapur",
        "asha_id": "ASHA-096P",
        "dob_date": date(1995, 1, 1),
        "pregnant_clean": "",
        "lmp_date_parsed": None,
        "edd_date_parsed": None,
        "anc_visit_dates_clean": [],
        "last_anc_bp_parsed": None,
        "last_hb_gdl_clean": None,
        "td_booster_eligible_clean": "",
        "td_doses_clean": {},
        "place_of_delivery_clean": "",
        "birth_weight_kg_clean": None,
        "hbnc_visits_done_clean": [],
        "child_vaccines_clean": {},
        "last_muac_cm_clean": None,
        "last_muac_date_parsed": None,
        "bilateral_pitting_oedema_clean": "",
        "ncd_condition_clean": "",
        "last_bp_check_date_parsed": None,
        "last_bp_reading_parsed": None,
        "last_sugar_check_date_parsed": None,
        "last_rbs_mg_dl_clean": None,
    }
    base.update(overrides)
    return pd.Series(base)


def test_anc_windows_and_post_edd_overdue(vis_spec):
    # ANC-2 opens at day 98, closes at day 182.
    # Open window -> due_today (priority 2)
    m_open = make_member(
        pregnant_clean="Y",
        lmp_date_parsed=TODAY - timedelta(days=120),
        anc_visit_dates_clean=[TODAY - timedelta(days=60)],
    )
    items = evaluate_member(m_open, vis_spec, TODAY)
    assert [(i.due_item, i.status, i.priority) for i in items if i.due_item.startswith("ANC-")] == [
        ("ANC-2", "due_today", 2)
    ]

    # Closes at day 182; day 183 -> overdue
    m_over = make_member(
        pregnant_clean="Y",
        lmp_date_parsed=TODAY - timedelta(days=183),
        anc_visit_dates_clean=[TODAY - timedelta(days=100)],
    )
    items_over = evaluate_member(m_over, vis_spec, TODAY)
    assert [(i.due_item, i.status) for i in items_over if i.due_item.startswith("ANC-")] == [("ANC-2", "overdue")]

    # Opens in 6 days -> due_this_week (priority 3)
    m_week = make_member(
        pregnant_clean="Y",
        lmp_date_parsed=TODAY - timedelta(days=92),
        anc_visit_dates_clean=[TODAY - timedelta(days=40)],
    )
    items_week = evaluate_member(m_week, vis_spec, TODAY)
    assert [(i.due_item, i.status, i.priority) for i in items_week if i.due_item.startswith("ANC-")] == [
        ("ANC-2", "due_this_week", 3)
    ]

    # Post-EDD (>280 days) with 3 ANC visits -> ANC-4 overdue; after 4 visits -> none
    m_edd = make_member(
        pregnant_clean="Y",
        lmp_date_parsed=TODAY - timedelta(days=290),
        edd_date_parsed=TODAY - timedelta(days=10),
        anc_visit_dates_clean=[
            TODAY - timedelta(days=220),
            TODAY - timedelta(days=150),
            TODAY - timedelta(days=80),
        ],
        td_doses_clean={
            "Td-1": TODAY - timedelta(days=220),
            "Td-2": TODAY - timedelta(days=180),
        },
    )
    assert [(i.due_item, i.status) for i in evaluate_member(m_edd, vis_spec, TODAY)] == [("ANC-4", "overdue")]

    m_done4 = make_member(
        pregnant_clean="Y",
        lmp_date_parsed=TODAY - timedelta(days=270),
        anc_visit_dates_clean=[
            TODAY - timedelta(days=210),
            TODAY - timedelta(days=150),
            TODAY - timedelta(days=80),
            TODAY - timedelta(days=10),
        ],
        td_doses_clean={
            "Td-1": TODAY - timedelta(days=210),
            "Td-2": TODAY - timedelta(days=170),
        },
    )
    assert evaluate_member(m_done4, vis_spec, TODAY) == []


def test_td_rules_booster_and_no_anc_suppression(vis_spec):
    # No ANC visit yet -> Td suppressed
    m_no_anc = make_member(
        pregnant_clean="Y",
        lmp_date_parsed=TODAY - timedelta(days=30),
        anc_visit_dates_clean=[],
    )
    assert [i.due_item for i in evaluate_member(m_no_anc, vis_spec, TODAY)] == ["ANC-1"]

    # Booster eligible with 1st ANC 29 days ago -> Td-BST overdue
    m_bst = make_member(
        pregnant_clean="Y",
        lmp_date_parsed=TODAY - timedelta(days=90),
        anc_visit_dates_clean=[TODAY - timedelta(days=29)],
        td_booster_eligible_clean="Y",
    )
    td_items = [i for i in evaluate_member(m_bst, vis_spec, TODAY) if i.due_item.startswith("Td-")]
    assert [(i.due_item, i.status) for i in td_items] == [("Td-BST", "overdue")]

    # Non-booster, Td-1 given 25 days ago -> Td-2 due in 3 days (due_this_week, priority 3)
    m_td2 = make_member(
        pregnant_clean="Y",
        lmp_date_parsed=TODAY - timedelta(days=90),
        anc_visit_dates_clean=[TODAY - timedelta(days=25)],
        td_booster_eligible_clean="N",
        td_doses_clean={"Td-1": TODAY - timedelta(days=25)},
    )
    td2_items = [i for i in evaluate_member(m_td2, vis_spec, TODAY) if i.due_item.startswith("Td-")]
    assert [(i.due_item, i.status, i.priority) for i in td2_items] == [("Td-2", "due_this_week", 3)]


def test_hrp_and_high_risk_priority_propagation(vis_spec):
    # Pregnant woman with Hb 6.8 (<7) and ANC-2 due_today + Td-1 due_today (within 28d grace)
    # VIS-5.1: ALL due_today/overdue items get priority 1
    m_hrp = make_member(
        pregnant_clean="Y",
        lmp_date_parsed=TODAY - timedelta(days=120),
        anc_visit_dates_clean=[TODAY - timedelta(days=20)],
        last_hb_gdl_clean=6.8,
        last_anc_bp_parsed=ParsedBP(110, 70, "110/70"),
    )
    items = evaluate_member(m_hrp, vis_spec, TODAY)
    assert {(i.due_item, i.status, i.priority) for i in items} == {
        ("ANC-2", "due_today", 1),
        ("Td-1", "due_today", 1),
        ("HRP-followup", "due_today", 1),
    }


def test_vaccine_boundaries_min_gap_exclusions_and_grace(vis_spec):
    # Child aged 42 days: OPV-1, Penta-1, RVV-1, fIPV-1, PCV-1 due_today;
    # BCG already done; OPV-0 past not_after (15d) excluded; HepB-0 excluded
    m_42 = make_member(
        dob_date=TODAY - timedelta(days=42),
        place_of_delivery_clean="institution",
        hbnc_visits_done_clean=[3, 7, 14, 21, 28, 42],
        child_vaccines_clean={"BCG": TODAY - timedelta(days=41)},
    )
    vax = {i.due_item: (i.status, i.priority) for i in evaluate_member(m_42, vis_spec, TODAY)}
    assert set(vax) == {"OPV-1", "Penta-1", "RVV-1", "fIPV-1", "PCV-1"}
    # Newborn <= 42d is high-risk (VIS-5.1), so due_today items get priority 1!
    assert all(st == "due_today" and pr == 1 for st, pr in vax.values())

    # Grace boundary: day 28 after due_date is STILL due_today; day 29 is overdue
    m_grace28 = make_member(
        dob_date=TODAY - timedelta(days=70),  # Penta-1 due at 42d (28d ago -> due_today)
        child_vaccines_clean={
            "BCG": TODAY - timedelta(days=70),
            "OPV-0": TODAY - timedelta(days=70),
        },
    )
    p1_28 = [i for i in evaluate_member(m_grace28, vis_spec, TODAY) if i.due_item == "Penta-1"][0]
    assert p1_28.status == "due_today"

    m_grace29 = make_member(
        dob_date=TODAY - timedelta(days=71),  # Penta-1 due 29d ago -> overdue
        child_vaccines_clean={
            "BCG": TODAY - timedelta(days=71),
            "OPV-0": TODAY - timedelta(days=71),
        },
    )
    p1_29 = [i for i in evaluate_member(m_grace29, vis_spec, TODAY) if i.due_item == "Penta-1"][0]
    assert p1_29.status == "overdue"

    # Child > 365d without Penta-3 never gets DPT-B1 or DPT-B2
    m_no_p3 = make_member(
        dob_date=TODAY - timedelta(days=500),
        child_vaccines_clean={
            "OPV-1": TODAY - timedelta(days=450),
            "OPV-2": TODAY - timedelta(days=420),
            "OPV-3": TODAY - timedelta(days=390),
        },
        last_muac_date_parsed=TODAY - timedelta(days=5),
    )
    items_no_p3 = {i.due_item for i in evaluate_member(m_no_p3, vis_spec, TODAY)}
    assert "DPT-B1" not in items_no_p3 and "DPT-B2" not in items_no_p3
    assert "Penta-1" not in items_no_p3  # past 365d not-after

    # Previous-dose min_gap pushing due_date past not_after_age -> excluded
    m_gap_past = make_member(
        dob_date=TODAY - timedelta(days=360),
        child_vaccines_clean={"Penta-1": TODAY - timedelta(days=10)},  # Penta-2 needs +28d -> 378d > 365d
        last_muac_date_parsed=TODAY - timedelta(days=5),
    )
    assert "Penta-2" not in {i.due_item for i in evaluate_member(m_gap_past, vis_spec, TODAY)}


def test_hbnc_home_vs_institution_and_single_item(vis_spec):
    # Home delivery baby born 7 days ago -> D1(dob), D3(dob+2), D7(dob+6 = yesterday)
    # VIS-4.1: latest on or before today (D7) if not done -> overdue (and only 1 HBNC item!)
    m_home = make_member(
        dob_date=TODAY - timedelta(days=7),
        place_of_delivery_clean="home",
        hbnc_visits_done_clean=[1, 3],
        child_vaccines_clean={
            "BCG": TODAY - timedelta(days=7),
            "OPV-0": TODAY - timedelta(days=7),
        },
    )
    hbnc = [i for i in evaluate_member(m_home, vis_spec, TODAY) if i.due_item.startswith("HBNC-")]
    assert [(i.due_item, i.status, i.priority) for i in hbnc] == [("HBNC-D7", "overdue", 1)]

    # Institution baby born 10 days ago, D3 & D7 done -> next is D14 (dob+13 = today+3)
    # -> due_this_week (priority 3 even though newborn!)
    m_inst = make_member(
        dob_date=TODAY - timedelta(days=10),
        place_of_delivery_clean="institution",
        hbnc_visits_done_clean=[3, 7],
        child_vaccines_clean={
            "BCG": TODAY - timedelta(days=10),
            "OPV-0": TODAY - timedelta(days=10),
        },
    )
    hbnc_inst = [i for i in evaluate_member(m_inst, vis_spec, TODAY) if i.due_item.startswith("HBNC-")]
    assert [(i.due_item, i.status, i.priority) for i in hbnc_inst] == [("HBNC-D14", "due_this_week", 3)]


def test_muac_and_ncd_rules_including_missing_dates(vis_spec):
    # Child aged 178 days, never measured -> due at 184d (6 days ahead) -> due_this_week (priority 3)
    m_178 = make_member(
        dob_date=TODAY - timedelta(days=178),
        child_vaccines_clean={"BCG": TODAY - timedelta(days=170)},
    )
    muac_178 = [i for i in evaluate_member(m_178, vis_spec, TODAY) if i.due_item == "MUAC-check"]
    assert [(i.status, i.priority) for i in muac_178] == [("due_this_week", 3)]

    # Child aged 177 days -> not eligible yet
    m_177 = make_member(dob_date=TODAY - timedelta(days=177))
    assert not any(i.due_item == "MUAC-check" for i in evaluate_member(m_177, vis_spec, TODAY))

    # Child with MUAC < 11.5 (high risk) and recheck due today -> priority 1
    m_sam = make_member(
        dob_date=TODAY - timedelta(days=400),
        last_muac_cm_clean=11.2,
        last_muac_date_parsed=TODAY - timedelta(days=30),
        child_vaccines_clean={"BCG": TODAY - timedelta(days=399)},
    )
    muac_sam = [i for i in evaluate_member(m_sam, vis_spec, TODAY) if i.due_item == "MUAC-check"]
    assert [(i.status, i.priority) for i in muac_sam] == [("due_today", 1)]

    # NCD HTN+DM: blank BP check date -> BP-followup overdue;
    # Sugar check 25d ago -> due in 5d (due_this_week); BP 150/95 -> high-risk P1 on overdue!
    m_ncd = make_member(
        ncd_condition_clean="HTN+DM",
        last_bp_check_date_parsed=None,
        last_bp_reading_parsed=ParsedBP(150, 95, "150/95"),
        last_sugar_check_date_parsed=TODAY - timedelta(days=25),
    )
    ncd_items = {i.due_item: (i.status, i.priority) for i in evaluate_member(m_ncd, vis_spec, TODAY)}
    assert ncd_items == {
        "BP-followup": ("overdue", 1),
        "Sugar-followup": ("due_this_week", 3),
    }


def test_duplicate_prevention_and_full_register_pipeline():
    required = [
        VIS_PROTOCOL_PATH,
        *(
            DATA_DIR / name
            for name in (
                "ashas.csv",
                "households.csv",
                "household_register.csv",
                "dev_truth_visit_list.csv",
                "dev_truth_visit_scope.csv",
            )
        ),
    ]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        pytest.skip(f"Requires local data/ files not tracked in git: {', '.join(missing)}")
    res = run_visit_pipeline()
    assert len(res.enriched_register) == 2234
    assert list(res.submission_df.columns) == ["member_id", "due_item", "priority"]
    assert not res.submission_df.duplicated(subset=["member_id", "due_item"]).any()
    assert set(res.submission_df["priority"]).issubset({1, 2, 3})

    # Verify dev-truth comparison structure
    cmp_res = compare_against_dev_truth(res.debug_df)
    assert cmp_res["scope_members_count"] == 229
    assert cmp_res["truth_rows_count"] == 39

    # Also verify duplicate safety in evaluate_register
    dup_df = res.enriched_register.head(2).iloc[[0, 0]].copy()
    # If two rows had same member_id and emitted items, evaluate_register raises ValueError
    if evaluate_member(dup_df.iloc[0], res.spec, TODAY):
        with pytest.raises(ValueError, match="Duplicate visit item"):
            evaluate_register(dup_df, res.spec, TODAY)
