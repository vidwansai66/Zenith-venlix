"""Dataset loading, multi-value parsing, and profiling helpers for the H5 household register."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd

from config import DATA_DIR

REQUIRED_REGISTER_COLUMNS = [
    "member_id",
    "household_id",
    "village",
    "asha_id",
    "name",
    "relation",
    "sex",
    "dob",
    "pregnant",
    "lmp_date",
    "edd",
    "anc_visit_dates",
    "last_anc_bp",
    "last_hb_gdl",
    "td_booster_eligible",
    "td_doses",
    "place_of_delivery",
    "birth_weight_kg",
    "hbnc_visits_done",
    "child_vaccines",
    "last_muac_cm",
    "last_muac_date",
    "bilateral_pitting_oedema",
    "ncd_condition",
    "last_bp_check_date",
    "last_bp_reading",
    "last_sugar_check_date",
    "last_rbs_mg_dl",
]

REQUIRED_HOUSEHOLD_COLUMNS = [
    "household_id",
    "village",
    "asha_id",
    "house_no",
    "head_member_id",
    "head_name",
    "members_count",
]

REQUIRED_ASHA_COLUMNS = ["asha_id", "asha_name", "villages"]


@dataclass(frozen=True)
class DatedCodeEntry:
    """Single CODE:YYYY-MM-DD token parsed from a multi-value cell."""

    raw_code: str
    date_str: str
    raw_token: str


def _validate_columns(df: pd.DataFrame, expected: List[str], name: str) -> None:
    missing = [col for col in expected if col not in df.columns]
    if missing:
        raise ValueError(f"{name} is missing required columns: {missing}")


def parse_semicolon_list(value: str) -> List[str]:
    """Split a ';'-separated cell into non-empty stripped tokens without inventing values."""
    if not value:
        return []
    return [part.strip() for part in str(value).split(";") if part.strip()]


def parse_dated_code_list(value: str) -> List[DatedCodeEntry]:
    """Parse ';'-separated CODE:YYYY-MM-DD tokens (e.g. child_vaccines, td_doses).

    Preserves raw codes and date strings verbatim; entries without ':' keep empty date_str
    so downstream cleaning/validation can inspect them explicitly rather than guessing.
    """
    entries: List[DatedCodeEntry] = []
    for token in parse_semicolon_list(value):
        if ":" in token:
            code, dt = token.split(":", 1)
            entries.append(DatedCodeEntry(raw_code=code.strip(), date_str=dt.strip(), raw_token=token))
        else:
            entries.append(DatedCodeEntry(raw_code=token, date_str="", raw_token=token))
    return entries


def load_ashas(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Load ashas.csv and parse the ';'-separated villages column into village_list."""
    df = pd.read_csv(data_dir / "ashas.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    _validate_columns(df, REQUIRED_ASHA_COLUMNS, "ashas.csv")
    df = df.copy()
    df["village_list"] = df["villages"].map(parse_semicolon_list)
    return df


def load_households(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Load households.csv preserving IDs and integer member counts."""
    df = pd.read_csv(
        data_dir / "households.csv",
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig",
    )
    _validate_columns(df, REQUIRED_HOUSEHOLD_COLUMNS, "households.csv")
    df = df.copy()
    df["members_count_int"] = pd.to_numeric(df["members_count"], errors="coerce")
    return df


def load_household_register(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Load household_register.csv preserving blank strings and raw multi-value cells."""
    df = pd.read_csv(
        data_dir / "household_register.csv",
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig",
    )
    _validate_columns(df, REQUIRED_REGISTER_COLUMNS, "household_register.csv")
    df = df.copy()
    df["anc_visit_date_list"] = df["anc_visit_dates"].map(parse_semicolon_list)
    df["hbnc_visit_list"] = df["hbnc_visits_done"].map(parse_semicolon_list)
    df["td_dose_entries"] = df["td_doses"].map(parse_dated_code_list)
    df["child_vaccine_entries"] = df["child_vaccines"].map(parse_dated_code_list)
    return df


def load_dev_visit_truth(
    data_dir: Path = DATA_DIR,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Load dev_truth_visit_list.csv and dev_truth_visit_scope.csv."""
    truth = pd.read_csv(
        data_dir / "dev_truth_visit_list.csv",
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig",
    )
    scope = pd.read_csv(
        data_dir / "dev_truth_visit_scope.csv",
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig",
    )
    return truth, scope


def profile_datasets(data_dir: Path = DATA_DIR) -> Dict[str, object]:
    """Compute a deterministic profiling summary across all visit-list datasets."""
    ashas = load_ashas(data_dir)
    households = load_households(data_dir)
    register = load_household_register(data_dir)
    dev_truth, dev_scope = load_dev_visit_truth(data_dir)

    non_empty_counts = {col: int((register[col] != "").sum()) for col in REQUIRED_REGISTER_COLUMNS}

    # Mapping integrity checks
    hh_merged = register.merge(
        households[["household_id", "village", "asha_id", "members_count_int"]],
        on="household_id",
        how="left",
        suffixes=("_reg", "_hh"),
    )
    village_mismatches = int((hh_merged["village_reg"] != hh_merged["village_hh"]).sum())
    asha_mismatches = int((hh_merged["asha_id_reg"] != hh_merged["asha_id_hh"]).sum())

    actual_counts = register.groupby("household_id").size().rename("actual_members")
    hh_counts = households.merge(actual_counts, on="household_id", how="left")
    count_mismatches = int((hh_counts["members_count_int"] != hh_counts["actual_members"]).sum())

    # Raw vaccine tokens and duplicate entries within a row
    raw_vaccine_codes = set()
    duplicate_vaccine_rows = 0
    for entries in register["child_vaccine_entries"]:
        seen = set()
        has_dup = False
        for entry in entries:
            raw_vaccine_codes.add(entry.raw_code)
            norm_key = "".join(ch for ch in entry.raw_code.lower() if ch.isalnum())
            if norm_key in seen:
                has_dup = True
            seen.add(norm_key)
        if has_dup:
            duplicate_vaccine_rows += 1

    bp_zero_rows = int((register["last_bp_reading"] == "0/0").sum())
    bp_spaced_rows = int(register["last_bp_reading"].str.contains(" ", regex=False).sum())

    scope_ids = set(dev_scope["member_id"])
    dev_households = int(register[register["member_id"].isin(scope_ids)]["household_id"].nunique())

    return {
        "ashas_rows": len(ashas),
        "households_rows": len(households),
        "register_rows": len(register),
        "unique_members": int(register["member_id"].nunique()),
        "unique_households": int(register["household_id"].nunique()),
        "unique_villages": int(register["village"].nunique()),
        "unique_ashas": int(register["asha_id"].nunique()),
        "dev_scope_members": len(dev_scope),
        "dev_scope_households": dev_households,
        "dev_truth_rows": len(dev_truth),
        "dev_truth_priorities": {str(k): int(v) for k, v in dev_truth["priority"].value_counts().items()},
        "dev_truth_statuses": {str(k): int(v) for k, v in dev_truth["status"].value_counts().items()},
        "village_mismatches": village_mismatches,
        "asha_mismatches": asha_mismatches,
        "household_count_mismatches": count_mismatches,
        "raw_vaccine_code_variants": len(raw_vaccine_codes),
        "duplicate_vaccine_rows": duplicate_vaccine_rows,
        "bp_zero_placeholder_rows": bp_zero_rows,
        "bp_spaced_rows": bp_spaced_rows,
        "non_empty_counts": non_empty_counts,
    }
