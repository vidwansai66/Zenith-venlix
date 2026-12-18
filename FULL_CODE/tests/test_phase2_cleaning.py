"""Phase 2 tests: cleaning, normalization, duplicate handling, audit log, and mappings."""

from __future__ import annotations

import hashlib
from datetime import date

import pandas as pd
import pytest

from config import DATA_DIR
from data_engine.cleaner import (
    CANONICAL_VACCINES,
    CleaningAuditReport,
    clean_dated_code_entries,
    clean_register,
    normalize_bp,
    normalize_vaccine_code,
    parse_float_value,
    parse_iso_date,
)
from data_engine.loader import (
    REQUIRED_REGISTER_COLUMNS,
    DatedCodeEntry,
    load_ashas,
    load_household_register,
    load_households,
    parse_dated_code_list,
    parse_semicolon_list,
)
from data_engine.mapping import enrich_with_mappings, validate_mappings


def test_vaccine_normalization_does_not_guess_unknown_codes():
    assert normalize_vaccine_code("penta1") == ("Penta-1", True)
    assert normalize_vaccine_code("PENTA 1") == ("Penta-1", True)
    assert normalize_vaccine_code("fIPV 2") == ("fIPV-2", True)
    assert normalize_vaccine_code("DPTB1") == ("DPT-B1", True)
    # Unknown code must be preserved and flagged as unknown, never guessed
    assert normalize_vaccine_code("JE-1") == ("JE-1", False)
    assert normalize_vaccine_code("Pentavalent-1") == ("Pentavalent-1", False)


def test_duplicate_vaccine_entries_keep_earliest_date_and_preserve_unknowns():
    audit = CleaningAuditReport()
    entries = [
        DatedCodeEntry("PENTA 1", "2025-05-10", "PENTA 1:2025-05-10"),
        DatedCodeEntry("penta-1", "2025-05-02", "penta-1:2025-05-02"),
        DatedCodeEntry("OPV-1", "", "OPV-1"),
        DatedCodeEntry("opv1", "2025-05-02", "opv1:2025-05-02"),
        DatedCodeEntry("JE-1", "2025-09-01", "JE-1:2025-09-01"),
    ]
    cleaned, unknown = clean_dated_code_entries(
        entries, "M-TEST1", "child_vaccines", CANONICAL_VACCINE_MAP_FROM_CONST(), audit
    )
    assert cleaned["Penta-1"] == date(2025, 5, 2)
    assert cleaned["OPV-1"] == date(2025, 5, 2)
    assert unknown == ["JE-1:2025-09-01"]
    cats = [e.category for e in audit.events]
    assert "deduplicated" in cats
    assert "unknown_code" in cats


def CANONICAL_VACCINE_MAP_FROM_CONST():
    from data_engine.cleaner import CANONICAL_VACCINE_MAP

    return CANONICAL_VACCINE_MAP


def test_bp_normalization_and_placeholders():
    audit = CleaningAuditReport()
    assert normalize_bp("", "M-1", "last_bp_reading", audit) is None
    assert normalize_bp("0/0", "M-1", "last_bp_reading", audit) is None
    assert normalize_bp("0 / 0", "M-1", "last_bp_reading", audit) is None
    spaced = normalize_bp("123 / 69", "M-1", "last_bp_reading", audit)
    assert (
        spaced is not None and spaced.systolic == 123 and spaced.diastolic == 69 and spaced.normalized_str == "123/69"
    )
    assert normalize_bp("bad-bp", "M-1", "last_bp_reading", audit) is None
    inv = normalize_bp("70/110", "M-1", "last_bp_reading", audit)
    assert inv is not None
    cats = [e.category for e in audit.events]
    assert "placeholder_unrecorded" in cats
    assert "normalized" in cats
    assert "invalid_value" in cats


def test_missing_and_invalid_values_never_invented():
    audit = CleaningAuditReport()
    assert parse_iso_date("", "M-1", "last_bp_check_date", audit) is None
    assert parse_iso_date("2026-02-30", "M-1", "last_bp_check_date", audit) is None
    assert parse_float_value("", "M-1", "last_hb_gdl", audit) is None
    assert parse_float_value("0", "M-1", "last_hb_gdl", audit) is None
    assert parse_float_value("abc", "M-1", "last_hb_gdl", audit) is None
    assert len(audit.events) == 3


def test_clean_register_full_dataset_and_source_preservation():
    # Snapshot hashes of original CSVs to prove source datasets are untouched
    source_files = ["ashas.csv", "households.csv", "household_register.csv"]
    missing = [str(DATA_DIR / fn) for fn in source_files if not (DATA_DIR / fn).is_file()]
    if missing:
        pytest.skip(f"Requires local data/ files not tracked in git: {', '.join(missing)}")
    before_hashes = {fn: hashlib.sha256((DATA_DIR / fn).read_bytes()).hexdigest() for fn in source_files}

    ashas = load_ashas()
    households = load_households()
    register = load_household_register()

    cleaned_df, audit = clean_register(register)
    mapping_result = validate_mappings(cleaned_df, households, ashas)
    enriched_df = enrich_with_mappings(cleaned_df, households, ashas)

    assert len(cleaned_df) == 2234
    assert len(enriched_df) == 2234
    assert len(audit.rejected_records) == 0
    assert mapping_result.is_valid
    assert mapping_result.issue_count if hasattr(mapping_result, "issue_count") else len(mapping_result.issues) == 0

    # Original raw columns must remain unchanged alongside clean columns
    assert cleaned_df["child_vaccines"].equals(register["child_vaccines"])
    assert cleaned_df["last_bp_reading"].equals(register["last_bp_reading"])

    # All 96 raw vaccine variants map into the 23 canonical VIS-3.1 codes with 0 unknowns
    all_unknown_vax = [u for lst in cleaned_df["child_vaccines_unknown"] for u in lst]
    assert all_unknown_vax == []
    all_clean_vax = {k for d in cleaned_df["child_vaccines_clean"] for k in d}
    assert all_clean_vax.issubset(set(CANONICAL_VACCINES))

    # Exact dataset cleaning counts observed in Phase 1
    summary = audit.summary()
    assert summary["events_by_category"].get("deduplicated") == 6
    assert summary["events_by_category"].get("placeholder_unrecorded") == 3
    assert summary["events_by_column"].get("last_bp_reading") == 8  # 3 '0/0' + 5 spaced BP

    # Blank NCD & MUAC dates stay None (never invented)
    htn_blank_bp = cleaned_df[
        cleaned_df["ncd_condition_clean"].str.contains("HTN") & (cleaned_df["last_bp_check_date"] == "")
    ]
    assert len(htn_blank_bp) == 3
    assert all(v is None for v in htn_blank_bp["last_bp_check_date_parsed"])

    after_hashes = {fn: hashlib.sha256((DATA_DIR / fn).read_bytes()).hexdigest() for fn in source_files}
    assert before_hashes == after_hashes


def _make_synthetic_register(rows: list[dict[str, str]]) -> pd.DataFrame:
    full_rows = []
    for raw in rows:
        base = {col: "" for col in REQUIRED_REGISTER_COLUMNS}
        base.update(raw)
        full_rows.append(base)
    df = pd.DataFrame(full_rows, dtype=str)
    df["anc_visit_date_list"] = df["anc_visit_dates"].map(parse_semicolon_list)
    df["hbnc_visit_list"] = df["hbnc_visits_done"].map(parse_semicolon_list)
    df["td_dose_entries"] = df["td_doses"].map(parse_dated_code_list)
    df["child_vaccine_entries"] = df["child_vaccines"].map(parse_dated_code_list)
    return df


def test_rejection_and_broken_mapping_detection_on_synthetic_rows():
    register = _make_synthetic_register(
        [
            {
                "member_id": "M-SYN-1",
                "household_id": "HH-SYN-1",
                "village": "Amrapur",
                "asha_id": "ASHA-SYN1",
                "name": "Asha Member 1",
                "relation": "head",
                "sex": "F",
                "dob": "1995-03-10",
            },
            {
                "member_id": "M-SYN-2",
                "household_id": "HH-SYN-2",
                "village": "Belwadi Tola",
                "asha_id": "ASHA-SYN1",
                "name": "Asha Member 2",
                "relation": "head",
                "sex": "M",
                "dob": "1990-07-15",
            },
            {
                "member_id": "M-SYN-3",
                "household_id": "HH-SYN-3",
                "village": "Amrapur",
                "asha_id": "ASHA-SYN1",
                "name": "Asha Member 3",
                "relation": "head",
                "sex": "F",
                "dob": "2024-01-20",
            },
        ]
    )
    # Inject a broken row (invalid dob) + duplicate member_id
    bad_row = register.iloc[0].copy()
    bad_row["member_id"] = "M-BAD-DOB"
    bad_row["dob"] = "not-a-date"
    dup_row = register.iloc[0].copy()
    test_reg = pd.concat([register, pd.DataFrame([bad_row, dup_row])], ignore_index=True)

    cleaned_df, audit = clean_register(test_reg)
    assert len(cleaned_df) == 3
    assert len(audit.rejected_records) == 2
    reasons = {r["reason"] for r in audit.rejected_records}
    assert "Missing or invalid dob (cannot determine age)" in reasons
    assert "Duplicate member_id in register" in reasons

    # Test mapping mismatch detection with inline tables
    ashas = pd.DataFrame(
        [
            {
                "asha_id": "ASHA-SYN1",
                "asha_name": "Sunaina Devi",
                "villages": "Amrapur;Belwadi Tola",
                "village_list": ["Amrapur", "Belwadi Tola"],
            }
        ]
    )
    households = pd.DataFrame(
        [
            {
                "household_id": "HH-SYN-1",
                "village": "Amrapur",
                "asha_id": "ASHA-SYN1",
                "house_no": "101",
                "head_member_id": "M-SYN-1",
                "head_name": "Asha Member 1",
                "members_count": "1",
            },
            {
                "household_id": "HH-SYN-2",
                "village": "Belwadi Tola",
                "asha_id": "ASHA-SYN1",
                "house_no": "102",
                "head_member_id": "M-SYN-2",
                "head_name": "Asha Member 2",
                "members_count": "1",
            },
        ]
    )
    bad_reg = register.iloc[:2].copy().reset_index(drop=True)
    bad_reg.loc[0, "village"] = "WrongVillage"
    bad_reg.loc[1, "asha_id"] = "ASHA-MISSING"
    res = validate_mappings(bad_reg, households, ashas)
    assert not res.is_valid
    cats = {i.category for i in res.issues}
    assert "member_household_village_mismatch" in cats
    assert "member_household_asha_mismatch" in cats
    assert "unknown_asha_in_member" in cats
