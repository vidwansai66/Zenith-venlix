"""Data cleaning, normalization, and audit reporting for the H5 household register.

Follows VIS-1.4 rules without inventing missing values or modifying source CSVs:
- Normalizes vaccine codes to the 23 canonical VIS-3.1 codes via case/space/hyphen folding.
- Deduplicates repeated vaccine entries per member using the earliest valid ISO date.
- Normalizes blood pressure readings (e.g. '123 / 69' -> '123/69', (123, 69)) and flags '0/0'
  placeholders as unrecorded (None) while keeping raw strings intact.
- Preserves blank cells as None rather than fabricating dates or readings.
- Records every normalization, deduplication, placeholder, and invalid entry in an audit report.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd

from data_engine.loader import DatedCodeEntry

# Canonical vaccine codes documented in 09_VIS_daily_visit_list_rules.md (VIS-3.1).
CANONICAL_VACCINES: Tuple[str, ...] = (
    "BCG",
    "HepB-0",
    "OPV-0",
    "OPV-1",
    "OPV-2",
    "OPV-3",
    "Penta-1",
    "Penta-2",
    "Penta-3",
    "RVV-1",
    "RVV-2",
    "RVV-3",
    "fIPV-1",
    "fIPV-2",
    "fIPV-3",
    "PCV-1",
    "PCV-2",
    "PCV-B",
    "MR-1",
    "MR-2",
    "OPV-B",
    "DPT-B1",
    "DPT-B2",
)

# Canonical Td codes documented in 09_VIS_daily_visit_list_rules.md (VIS-2.2).
CANONICAL_TD_CODES: Tuple[str, ...] = ("Td-1", "Td-2", "Td-BST")


def alnum_key(code: str) -> str:
    """Fold case, spaces, hyphens, and punctuation to match VIS-1.4 and evaluate.py item_key."""
    return re.sub(r"[^a-z0-9]", "", str(code).lower())


CANONICAL_VACCINE_MAP: Dict[str, str] = {alnum_key(c): c for c in CANONICAL_VACCINES}
CANONICAL_TD_MAP: Dict[str, str] = {alnum_key(c): c for c in CANONICAL_TD_CODES}


@dataclass(frozen=True)
class AuditEvent:
    """Single cleaning, flagging, or rejection event."""

    member_id: str
    column: str
    # normalized | deduplicated | placeholder_unrecorded | invalid_value
    # | unknown_code | rejected_record | mapping_mismatch
    category: str
    action: str
    raw_value: str
    cleaned_value: str
    details: str


@dataclass(frozen=True)
class ParsedBP:
    """Normalized blood pressure reading."""

    systolic: int
    diastolic: int
    normalized_str: str


@dataclass
class CleaningAuditReport:
    """Collects every transformation, invalid value, and rejected record."""

    total_rows_input: int = 0
    total_rows_output: int = 0
    events: List[AuditEvent] = field(default_factory=list)
    rejected_records: List[Dict[str, str]] = field(default_factory=list)

    def add(
        self,
        member_id: str,
        column: str,
        category: str,
        action: str,
        raw_value: str,
        cleaned_value: str,
        details: str,
    ) -> None:
        self.events.append(
            AuditEvent(
                member_id=member_id,
                column=column,
                category=category,
                action=action,
                raw_value=raw_value,
                cleaned_value=cleaned_value,
                details=details,
            )
        )

    def reject(self, member_id: str, reason: str, raw_row: Dict[str, str]) -> None:
        self.rejected_records.append({"member_id": member_id, "reason": reason, "raw_row": dict(raw_row)})
        self.add(
            member_id,
            "__row__",
            "rejected_record",
            "reject",
            str(raw_row.get("dob", "")),
            "",
            reason,
        )

    def summary(self) -> Dict[str, object]:
        by_category: Dict[str, int] = {}
        by_column: Dict[str, int] = {}
        for ev in self.events:
            by_category[ev.category] = by_category.get(ev.category, 0) + 1
            by_column[ev.column] = by_column.get(ev.column, 0) + 1
        return {
            "total_rows_input": self.total_rows_input,
            "total_rows_output": self.total_rows_output,
            "rejected_records_count": len(self.rejected_records),
            "total_audit_events": len(self.events),
            "events_by_category": dict(sorted(by_category.items())),
            "events_by_column": dict(sorted(by_column.items())),
        }

    def to_dict(self) -> Dict[str, object]:
        return {
            "summary": self.summary(),
            "rejected_records": self.rejected_records,
            "events": [asdict(ev) for ev in self.events],
        }


def parse_iso_date(
    raw: str,
    member_id: str,
    column: str,
    audit: CleaningAuditReport,
) -> Optional[date]:
    """Parse YYYY-MM-DD strictly. Blank returns None; non-blank invalid returns None + audit event."""
    val = (raw or "").strip()
    if not val:
        return None
    try:
        return date.fromisoformat(val)
    except ValueError:
        audit.add(
            member_id,
            column,
            "invalid_value",
            "clear_invalid_date",
            raw,
            "",
            "Not a valid YYYY-MM-DD date",
        )
        return None


def parse_float_value(
    raw: str,
    member_id: str,
    column: str,
    audit: CleaningAuditReport,
    min_exclusive: float = 0.0,
) -> Optional[float]:
    """Parse positive numeric float without inventing missing values."""
    val = (raw or "").strip()
    if not val:
        return None
    try:
        num = float(val)
    except ValueError:
        audit.add(
            member_id,
            column,
            "invalid_value",
            "clear_invalid_number",
            raw,
            "",
            "Non-numeric value",
        )
        return None
    if num <= min_exclusive:
        audit.add(
            member_id,
            column,
            "placeholder_unrecorded",
            "clear_non_positive_number",
            raw,
            "",
            f"Value <= {min_exclusive} treated as invalid/unrecorded",
        )
        return None
    return num


def normalize_bp(
    raw: str,
    member_id: str,
    column: str,
    audit: CleaningAuditReport,
) -> Optional[ParsedBP]:
    """Normalize BP string (VIS-1.4: '0/0' and blank mean unrecorded)."""
    val = (raw or "").strip()
    if not val:
        return None

    compact = re.sub(r"\s+", "", val)
    if compact in {"0/0", "00/00"}:
        audit.add(
            member_id,
            column,
            "placeholder_unrecorded",
            "clear_bp_placeholder",
            raw,
            "",
            "VIS-1.4 placeholder '0/0' treated as unrecorded",
        )
        return None

    m = re.match(r"^(\d{1,3})\s*/\s*(\d{1,3})$", val)
    if not m:
        audit.add(
            member_id,
            column,
            "invalid_value",
            "clear_invalid_bp",
            raw,
            "",
            "Unparseable BP format",
        )
        return None

    sys_v, dia_v = int(m.group(1)), int(m.group(2))
    if sys_v <= 0 or dia_v <= 0:
        audit.add(
            member_id,
            column,
            "placeholder_unrecorded",
            "clear_zero_bp_component",
            raw,
            "",
            "Zero systolic/diastolic component treated as unrecorded",
        )
        return None
    if sys_v <= dia_v:
        audit.add(
            member_id,
            column,
            "invalid_value",
            "flag_inverted_bp",
            raw,
            f"{sys_v}/{dia_v}",
            "Systolic <= diastolic; preserved with flag for inspection",
        )

    norm_str = f"{sys_v}/{dia_v}"
    if val != norm_str:
        audit.add(
            member_id,
            column,
            "normalized",
            "normalize_bp_whitespace",
            raw,
            norm_str,
            "Removed whitespace around '/'",
        )
    return ParsedBP(systolic=sys_v, diastolic=dia_v, normalized_str=norm_str)


def normalize_vaccine_code(raw_code: str, canonical_map: Dict[str, str] = CANONICAL_VACCINE_MAP) -> Tuple[str, bool]:
    """Map raw vaccine spelling to canonical VIS code if exact alphanumeric match exists.

    Returns (code, is_known_canonical). Never guesses unrelated codes.
    """
    key = alnum_key(raw_code)
    if key in canonical_map:
        return canonical_map[key], True
    return raw_code.strip(), False


def clean_dated_code_entries(
    entries: Iterable[DatedCodeEntry],
    member_id: str,
    column: str,
    canonical_map: Dict[str, str],
    audit: CleaningAuditReport,
) -> Tuple[Dict[str, Optional[date]], List[str]]:
    """Normalize and deduplicate dated code entries keeping the earliest valid date (VIS-1.4).

    Returns:
      - dict mapping canonical_code -> earliest valid date (or None if recorded without valid date)
      - list of unknown raw codes preserved (never silently discarded)
    """
    cleaned: Dict[str, Optional[date]] = {}
    unknown_codes: List[str] = []

    for entry in entries:
        canon, known = normalize_vaccine_code(entry.raw_code, canonical_map)
        if not known:
            audit.add(
                member_id,
                column,
                "unknown_code",
                "preserve_unknown_code",
                entry.raw_token,
                canon,
                "Code not present in protocol canonical list; preserved as unmapped",
            )
            unknown_codes.append(entry.raw_token)
            continue

        if entry.raw_code != canon:
            audit.add(
                member_id,
                column,
                "normalized",
                "normalize_code",
                entry.raw_code,
                canon,
                f"Normalized {column} spelling to canonical protocol code",
            )

        parsed_dt = parse_iso_date(entry.date_str, member_id, column, audit) if entry.date_str else None
        if not entry.date_str:
            audit.add(
                member_id,
                column,
                "invalid_value",
                "missing_dose_date",
                entry.raw_token,
                canon,
                "Dose entry has no ':YYYY-MM-DD' date; kept code with date=None",
            )

        if canon not in cleaned:
            cleaned[canon] = parsed_dt
        else:
            prev_dt = cleaned[canon]
            if prev_dt is None and parsed_dt is not None:
                chosen = parsed_dt
            elif prev_dt is not None and parsed_dt is not None:
                chosen = min(prev_dt, parsed_dt)
            else:
                chosen = prev_dt
            cleaned[canon] = chosen
            audit.add(
                member_id,
                column,
                "deduplicated",
                "keep_earliest_date",
                f"{canon}:{prev_dt} | {entry.raw_token}",
                f"{canon}:{chosen}",
                "VIS-1.4 duplicate entry collapsed to earliest date",
            )

    return cleaned, unknown_codes


def clean_flag(raw: str, allowed: set[str], member_id: str, column: str, audit: CleaningAuditReport) -> str:
    """Normalize Y/N flags; blank stays ''; unexpected values are flagged and preserved as ''."""
    val = (raw or "").strip().upper()
    if not val:
        return ""
    if val in allowed:
        if val != raw:
            audit.add(
                member_id,
                column,
                "normalized",
                "uppercase_flag",
                raw,
                val,
                "Trimmed/uppercased flag",
            )
        return val
    audit.add(
        member_id,
        column,
        "invalid_value",
        "clear_unexpected_flag",
        raw,
        "",
        f"Expected one of {sorted(allowed)}",
    )
    return ""


def clean_register(
    register_df: pd.DataFrame,
    canonical_vaccines: Optional[Iterable[str]] = None,
) -> Tuple[pd.DataFrame, CleaningAuditReport]:
    """Clean and normalize the loaded household_register DataFrame without modifying raw columns.

    Original CSV columns remain intact alongside added `*_clean` / `*_parsed` columns.
    """
    audit = CleaningAuditReport(total_rows_input=len(register_df))
    vax_map = {alnum_key(c): c for c in canonical_vaccines} if canonical_vaccines else CANONICAL_VACCINE_MAP

    df = register_df.copy()
    seen_member_ids: set[str] = set()
    keep_mask: List[bool] = []

    dob_parsed: List[Optional[date]] = []
    lmp_parsed: List[Optional[date]] = []
    edd_parsed: List[Optional[date]] = []
    last_muac_date_parsed: List[Optional[date]] = []
    last_bp_check_date_parsed: List[Optional[date]] = []
    last_sugar_check_date_parsed: List[Optional[date]] = []

    last_anc_bp_parsed: List[Optional[ParsedBP]] = []
    last_bp_reading_parsed: List[Optional[ParsedBP]] = []

    last_hb_clean: List[Optional[float]] = []
    birth_weight_clean: List[Optional[float]] = []
    last_muac_cm_clean: List[Optional[float]] = []
    last_rbs_clean: List[Optional[float]] = []

    pregnant_clean: List[str] = []
    td_booster_clean: List[str] = []
    oedema_clean: List[str] = []
    ncd_clean: List[str] = []
    pod_clean: List[str] = []

    anc_dates_clean: List[List[date]] = []
    hbnc_days_clean: List[List[int]] = []
    td_doses_clean: List[Dict[str, Optional[date]]] = []
    td_unknown: List[List[str]] = []
    vaccines_clean: List[Dict[str, Optional[date]]] = []
    vaccines_unknown: List[List[str]] = []

    for _, row in df.iterrows():
        mid = str(row["member_id"]).strip()
        if not mid:
            audit.reject("<MISSING_ID>", "Missing member_id", row.to_dict())
            keep_mask.append(False)
            continue
        if mid in seen_member_ids:
            audit.reject(mid, "Duplicate member_id in register", row.to_dict())
            keep_mask.append(False)
            continue
        seen_member_ids.add(mid)

        dob_val = parse_iso_date(row["dob"], mid, "dob", audit)
        if dob_val is None:
            audit.reject(mid, "Missing or invalid dob (cannot determine age)", row.to_dict())
            keep_mask.append(False)
            continue

        keep_mask.append(True)
        dob_parsed.append(dob_val)
        lmp_parsed.append(parse_iso_date(row["lmp_date"], mid, "lmp_date", audit))
        edd_parsed.append(parse_iso_date(row["edd"], mid, "edd", audit))
        last_muac_date_parsed.append(parse_iso_date(row["last_muac_date"], mid, "last_muac_date", audit))
        last_bp_check_date_parsed.append(parse_iso_date(row["last_bp_check_date"], mid, "last_bp_check_date", audit))
        last_sugar_check_date_parsed.append(
            parse_iso_date(row["last_sugar_check_date"], mid, "last_sugar_check_date", audit)
        )

        last_anc_bp_parsed.append(normalize_bp(row["last_anc_bp"], mid, "last_anc_bp", audit))
        last_bp_reading_parsed.append(normalize_bp(row["last_bp_reading"], mid, "last_bp_reading", audit))

        last_hb_clean.append(parse_float_value(row["last_hb_gdl"], mid, "last_hb_gdl", audit))
        birth_weight_clean.append(parse_float_value(row["birth_weight_kg"], mid, "birth_weight_kg", audit))
        last_muac_cm_clean.append(parse_float_value(row["last_muac_cm"], mid, "last_muac_cm", audit))
        last_rbs_clean.append(parse_float_value(row["last_rbs_mg_dl"], mid, "last_rbs_mg_dl", audit))

        pregnant_clean.append(clean_flag(row["pregnant"], {"Y", "N"}, mid, "pregnant", audit))
        td_booster_clean.append(
            clean_flag(
                row["td_booster_eligible"],
                {"Y", "N"},
                mid,
                "td_booster_eligible",
                audit,
            )
        )
        oedema_clean.append(
            clean_flag(
                row["bilateral_pitting_oedema"],
                {"Y", "N"},
                mid,
                "bilateral_pitting_oedema",
                audit,
            )
        )

        ncd_val = str(row["ncd_condition"]).strip().upper()
        if ncd_val and ncd_val not in {"HTN", "DM", "HTN+DM"}:
            audit.add(
                mid,
                "ncd_condition",
                "invalid_value",
                "flag_unexpected_ncd",
                row["ncd_condition"],
                ncd_val,
                "Unexpected NCD value",
            )
        ncd_clean.append(ncd_val)

        pod_val = str(row["place_of_delivery"]).strip().lower()
        if pod_val and pod_val not in {"institution", "home"}:
            audit.add(
                mid,
                "place_of_delivery",
                "invalid_value",
                "flag_unexpected_pod",
                row["place_of_delivery"],
                pod_val,
                "Unexpected place_of_delivery",
            )
        pod_clean.append(pod_val)

        # ANC visit dates
        anc_parsed_list: List[date] = []
        for dt_str in row["anc_visit_date_list"]:
            d_obj = parse_iso_date(dt_str, mid, "anc_visit_dates", audit)
            if d_obj is not None:
                if d_obj in anc_parsed_list:
                    audit.add(
                        mid,
                        "anc_visit_dates",
                        "deduplicated",
                        "dedup_anc_date",
                        dt_str,
                        dt_str,
                        "Duplicate ANC visit date",
                    )
                else:
                    anc_parsed_list.append(d_obj)
        anc_dates_clean.append(sorted(anc_parsed_list))

        # HBNC visit days
        hbnc_list: List[int] = []
        for day_str in row["hbnc_visit_list"]:
            try:
                day_int = int(day_str)
            except ValueError:
                audit.add(
                    mid,
                    "hbnc_visits_done",
                    "invalid_value",
                    "drop_non_int_hbnc_day",
                    day_str,
                    "",
                    "Non-integer HBNC day",
                )
                continue
            if day_int not in hbnc_list:
                hbnc_list.append(day_int)
            else:
                audit.add(
                    mid,
                    "hbnc_visits_done",
                    "deduplicated",
                    "dedup_hbnc_day",
                    day_str,
                    day_str,
                    "Duplicate HBNC day",
                )
        hbnc_days_clean.append(sorted(hbnc_list))

        # Td doses & child vaccines
        td_dict, td_unk = clean_dated_code_entries(row["td_dose_entries"], mid, "td_doses", CANONICAL_TD_MAP, audit)
        td_doses_clean.append(td_dict)
        td_unknown.append(td_unk)

        vax_dict, vax_unk = clean_dated_code_entries(
            row["child_vaccine_entries"], mid, "child_vaccines", vax_map, audit
        )
        vaccines_clean.append(vax_dict)
        vaccines_unknown.append(vax_unk)

    cleaned_df = df.loc[keep_mask].copy().reset_index(drop=True)
    cleaned_df["dob_date"] = dob_parsed
    cleaned_df["lmp_date_parsed"] = lmp_parsed
    cleaned_df["edd_date_parsed"] = edd_parsed
    cleaned_df["last_muac_date_parsed"] = last_muac_date_parsed
    cleaned_df["last_bp_check_date_parsed"] = last_bp_check_date_parsed
    cleaned_df["last_sugar_check_date_parsed"] = last_sugar_check_date_parsed
    cleaned_df["last_anc_bp_parsed"] = last_anc_bp_parsed
    cleaned_df["last_bp_reading_parsed"] = last_bp_reading_parsed
    cleaned_df["last_hb_gdl_clean"] = last_hb_clean
    cleaned_df["birth_weight_kg_clean"] = birth_weight_clean
    cleaned_df["last_muac_cm_clean"] = last_muac_cm_clean
    cleaned_df["last_rbs_mg_dl_clean"] = last_rbs_clean
    cleaned_df["pregnant_clean"] = pregnant_clean
    cleaned_df["td_booster_eligible_clean"] = td_booster_clean
    cleaned_df["bilateral_pitting_oedema_clean"] = oedema_clean
    cleaned_df["ncd_condition_clean"] = ncd_clean
    cleaned_df["place_of_delivery_clean"] = pod_clean
    cleaned_df["anc_visit_dates_clean"] = anc_dates_clean
    cleaned_df["hbnc_visits_done_clean"] = hbnc_days_clean
    cleaned_df["td_doses_clean"] = td_doses_clean
    cleaned_df["td_doses_unknown"] = td_unknown
    cleaned_df["child_vaccines_clean"] = vaccines_clean
    cleaned_df["child_vaccines_unknown"] = vaccines_unknown

    audit.total_rows_output = len(cleaned_df)
    return cleaned_df, audit
