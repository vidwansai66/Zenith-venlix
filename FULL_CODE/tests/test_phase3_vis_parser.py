"""Phase 3 tests: VIS protocol table parser, validation checks, and fault-injection edge cases."""

from __future__ import annotations

import hashlib
import json

import pytest

from config import TODAY_ISO, VIS_PROTOCOL_PATH
from data_engine.cleaner import CANONICAL_VACCINES
from data_engine.vis_parser import (
    REQUIRED_SECTIONS,
    VISParseError,
    format_parser_audit_markdown,
    parse_vis_markdown,
    parse_vis_protocol,
    save_structured_vis_outputs,
)

_SKIP_NO_VIS = pytest.mark.skipif(
    not VIS_PROTOCOL_PATH.is_file(),
    reason=f"Requires local VIS protocol file not tracked in git: {VIS_PROTOCOL_PATH}",
)


@_SKIP_NO_VIS
def test_parse_real_vis_protocol_tables_and_metadata():
    before_hash = hashlib.sha256(VIS_PROTOCOL_PATH.read_bytes()).hexdigest()
    spec = parse_vis_protocol(strict=True)

    assert spec.is_valid
    assert spec.reference_date == TODAY_ISO == "2026-10-26"
    assert spec.due_this_week_start == "2026-10-27"
    assert spec.due_this_week_end == "2026-11-01"
    assert set(REQUIRED_SECTIONS).issubset(spec.sections.keys())
    assert len(spec.sections) == 14
    assert len(spec.sources) == 5

    # VIS-1.3 counting conventions
    assert spec.counting_conventions == {
        "upcoming_horizon_days": 6,
        "grace_days": 28,
        "followup_interval_days": 30,
        "td2_gap_days": 28,
        "vaccine_list_age_to_days": 2554,
        "hbnc_age_to_days": 42,
        "muac_age_from_days": 184,
        "muac_age_to_days": 1824,
    }

    # VIS-2.1 ANC windows
    assert [(r.item, r.opens_days_since_lmp, r.closes_days_since_lmp) for r in spec.anc_rules] == [
        ("ANC-1", 0, 84),
        ("ANC-2", 98, 182),
        ("ANC-3", 196, 238),
        ("ANC-4", 252, 280),
    ]

    # VIS-3.1 vaccines match cleaner.CANONICAL_VACCINES exactly
    assert tuple(v.item for v in spec.vaccine_rules) == CANONICAL_VACCINES
    hepb0 = next(v for v in spec.vaccine_rules if v.item == "HepB-0")
    assert hepb0.due_from_age_days == 0 and hepb0.not_after_age_days == 0 and hepb0.previous_dose is None
    dpt_b1 = next(v for v in spec.vaccine_rules if v.item == "DPT-B1")
    assert (
        dpt_b1.due_from_age_days,
        dpt_b1.not_after_age_days,
        dpt_b1.previous_dose,
        dpt_b1.min_gap_days,
    ) == (
        490,
        2554,
        "Penta-3",
        180,
    )
    dpt_b2 = next(v for v in spec.vaccine_rules if v.item == "DPT-B2")
    assert (
        dpt_b2.due_from_age_days,
        dpt_b2.not_after_age_days,
        dpt_b2.previous_dose,
        dpt_b2.min_gap_days,
    ) == (
        1827,
        2554,
        "DPT-B1",
        None,
    )

    # VIS-4.1 HBNC schedules
    assert spec.hbnc_schedules["institution"].visit_days == [3, 7, 14, 21, 28, 42]
    assert spec.hbnc_schedules["home"].visit_days == [1, 3, 7, 14, 21, 28, 42]

    # VIS-5.1 high-risk thresholds
    assert spec.high_risk_thresholds == {
        "pregnancy_hb_below_gdl": 7,
        "systolic_at_or_above": 140,
        "diastolic_at_or_above": 90,
        "muac_below_cm": 11.5,
        "newborn_age_max_days": 42,
    }

    # VIS-6.1 priorities
    assert [p.priority for p in spec.priority_tiers] == [1, 2, 3]
    assert hashlib.sha256(VIS_PROTOCOL_PATH.read_bytes()).hexdigest() == before_hash


@_SKIP_NO_VIS
def test_structured_export_and_audit_report(tmp_path):
    spec = parse_vis_protocol(strict=True)
    json_p, md_p = save_structured_vis_outputs(spec, tmp_path)
    data = json.loads(json_p.read_text(encoding="utf-8"))
    assert data["validation"]["is_valid"] is True
    assert data["validation"]["error_count"] == 0
    assert len(data["vaccine_rules"]) == 23
    report_txt = format_parser_audit_markdown(spec)
    assert "Validation Status:** `PASS`" in report_txt
    assert md_p.read_text(encoding="utf-8") == report_txt


@_SKIP_NO_VIS
def test_detects_missing_section_and_duplicate_section_id():
    raw = VIS_PROTOCOL_PATH.read_text(encoding="utf-8")
    missing_sec = raw.replace("### VIS-4.1 HBNC visit days", "### VIS-9.9 Unknown")
    spec = parse_vis_markdown(missing_sec, strict=False)
    assert not spec.is_valid
    assert any(i.code == "MISSING_SECTION" and i.section_id == "VIS-4.1" for i in spec.issues)

    dup_sec = raw + "\n### VIS-2.1 Duplicate\n"
    spec_dup = parse_vis_markdown(dup_sec, strict=False)
    assert not spec_dup.is_valid
    assert any(i.code == "DUPLICATE_SECTION_ID" and i.section_id == "VIS-2.1" for i in spec_dup.issues)


@_SKIP_NO_VIS
def test_detects_invalid_date_and_reference_date_mismatch():
    raw = VIS_PROTOCOL_PATH.read_text(encoding="utf-8")
    bad_date = raw.replace("2026-10-26", "2026-02-30", 1)
    spec_bad = parse_vis_markdown(bad_date, strict=False)
    assert any(i.code == "INVALID_DATE" for i in spec_bad.issues)

    wrong_ref = raw.replace("2026-10-26", "2026-11-15", 1)
    spec_wrong = parse_vis_markdown(wrong_ref, strict=False)
    assert any(i.code == "REFERENCE_DATE_MISMATCH" for i in spec_wrong.issues)


@_SKIP_NO_VIS
def test_detects_duplicate_rule_missing_field_and_unsupported_values():
    raw = VIS_PROTOCOL_PATH.read_text(encoding="utf-8")

    # Duplicate vaccine row + dangling previous dose + negative age
    mutated = raw.replace(
        "| DPT-B2 | 1827 | 2554 | DPT-B1 | - |",
        "| DPT-B2 | 1827 | 2554 | MISSING-PREV | - |\n| BCG | 0 | 365 | - | - |",
    )
    # Unsupported place of delivery in VIS-4.1
    mutated = mutated.replace("| home | 1,3,7,14,21,28,42 |", "| clinic | 1,3,7 |")
    # Missing cell in VIS-2.1
    mutated = mutated.replace("| ANC-4 | 252 | 280 |", "| ANC-4 | 252 | |")

    with pytest.raises(VISParseError):
        parse_vis_markdown(mutated, strict=True)

    spec = parse_vis_markdown(mutated, strict=False)
    codes = {i.code for i in spec.issues}
    assert "DUPLICATE_RULE_ID" in codes
    assert "DANGLING_PREVIOUS_DOSE" in codes
    assert "UNSUPPORTED_VALUE" in codes
    assert "MISSING_CELL" in codes
