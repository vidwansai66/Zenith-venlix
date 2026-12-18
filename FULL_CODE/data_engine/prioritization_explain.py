"""Deterministic explanation builder and data-quality flag extractor for VIS prioritization.

Strictly diagnostic and traceable:
- Does NOT alter P1/P2/P3 assignments, overdue status, or VIS thresholds.
- Does NOT modify clinical rule approval metadata (preserves UNAPPROVED_DRAFT).
- Does NOT invoke LLMs or invent missing clinical values.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, Iterable, List, Mapping, Optional

from data_engine.rules import VisitItem

VIS_RULE_VERSION = "VIS-1.0"
VIS_RULE_APPROVAL_STATUS = "UNAPPROVED_DRAFT"
VIS_REQUIRES_HUMAN_REVIEW = True

PRIORITY_CATEGORY_MAP = {
    1: "P1_URGENT_HIGH_RISK",
    2: "P2_OVERDUE_OR_DUE_TODAY",
    3: "P3_UPCOMING_THIS_WEEK",
}


def _iso_str(val: Any) -> Optional[str]:
    if val is None or val == "":
        return None
    if isinstance(val, date):
        return val.isoformat()
    return str(val)


def _get(row: Mapping[str, Any], key: str, default: Any = None) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


def build_visit_explanation(
    item: VisitItem,
    member_row: Mapping[str, Any],
    evaluation_date_iso: str,
    evaluated_at_iso: Optional[str] = None,
) -> Dict[str, Any]:
    """Build an explainable, traceable summary for a single deterministic VIS VisitItem."""
    visit_key = f"{item.member_id}::{item.due_item}"
    due_date_iso = _iso_str(item.due_date)
    priority_cat = PRIORITY_CATEGORY_MAP.get(int(item.priority), f"P{item.priority}")

    facts: List[Dict[str, str]] = [
        {
            "field": "visit_status",
            "label": "VIS Schedule Status",
            "value": str(item.status),
            "source_column": "computed_schedule",
        }
    ]
    if due_date_iso:
        facts.append(
            {
                "field": "due_date",
                "label": "Computed Due Date",
                "value": due_date_iso,
                "source_column": "computed_schedule",
            }
        )
    if item.is_high_risk:
        facts.append(
            {
                "field": "is_high_risk",
                "label": "VIS-5.1 High-Risk Flag",
                "value": "true",
                "source_column": "vis_5_1_high_risk",
            }
        )

    sec = item.source_section
    if sec in ("VIS-2.1", "VIS-2.2", "VIS-2.3"):
        preg = _get(member_row, "pregnant_clean")
        lmp = _iso_str(_get(member_row, "lmp_date_parsed"))
        edd = _iso_str(_get(member_row, "edd_date_parsed"))
        hb = _get(member_row, "last_hb_gdl_clean")
        anc_bp = _get(member_row, "last_anc_bp_parsed")
        if preg:
            facts.append(
                {
                    "field": "pregnant",
                    "label": "Pregnant",
                    "value": str(preg),
                    "source_column": "pregnant",
                }
            )
        if lmp:
            facts.append(
                {
                    "field": "lmp_date",
                    "label": "LMP Date",
                    "value": lmp,
                    "source_column": "lmp_date",
                }
            )
        if edd:
            facts.append({"field": "edd", "label": "EDD", "value": edd, "source_column": "edd"})
        if hb is not None:
            facts.append(
                {
                    "field": "last_hb_gdl",
                    "label": "Last Hb (g/dL)",
                    "value": str(hb),
                    "source_column": "last_hb_gdl",
                }
            )
        if anc_bp is not None:
            bp_str = getattr(anc_bp, "normalized_str", str(anc_bp))
            facts.append(
                {
                    "field": "last_anc_bp",
                    "label": "Last ANC BP",
                    "value": str(bp_str),
                    "source_column": "last_anc_bp",
                }
            )
    elif sec == "VIS-3.1":
        dob = _iso_str(_get(member_row, "dob_date"))
        if dob:
            facts.append(
                {
                    "field": "dob",
                    "label": "Date of Birth",
                    "value": dob,
                    "source_column": "dob",
                }
            )
    elif sec == "VIS-4.1":
        pod = _get(member_row, "place_of_delivery_clean")
        if pod:
            facts.append(
                {
                    "field": "place_of_delivery",
                    "label": "Place of Delivery",
                    "value": str(pod),
                    "source_column": "place_of_delivery",
                }
            )
    elif sec == "VIS-5.2":
        muac = _get(member_row, "last_muac_cm_clean")
        muac_dt = _iso_str(_get(member_row, "last_muac_date_parsed"))
        if muac is not None:
            facts.append(
                {
                    "field": "last_muac_cm",
                    "label": "Last MUAC (cm)",
                    "value": str(muac),
                    "source_column": "last_muac_cm",
                }
            )
        if muac_dt:
            facts.append(
                {
                    "field": "last_muac_date",
                    "label": "Last MUAC Date",
                    "value": muac_dt,
                    "source_column": "last_muac_date",
                }
            )
    elif sec == "VIS-5.3":
        cond = _get(member_row, "ncd_condition_clean")
        bp_dt = _iso_str(_get(member_row, "last_bp_check_date_parsed"))
        sugar_dt = _iso_str(_get(member_row, "last_sugar_check_date_parsed"))
        if cond:
            facts.append(
                {
                    "field": "ncd_condition",
                    "label": "NCD Condition",
                    "value": str(cond),
                    "source_column": "ncd_condition",
                }
            )
        if bp_dt:
            facts.append(
                {
                    "field": "last_bp_check_date",
                    "label": "Last BP Check",
                    "value": bp_dt,
                    "source_column": "last_bp_check_date",
                }
            )
        if sugar_dt:
            facts.append(
                {
                    "field": "last_sugar_check_date",
                    "label": "Last Sugar Check",
                    "value": sugar_dt,
                    "source_column": "last_sugar_check_date",
                }
            )

    due_clause = f" (due {due_date_iso})" if due_date_iso else " (no prior check date recorded)"
    risk_clause = (
        " Elevated to Priority 1 due to VIS-5.1 high-risk criteria."
        if item.is_high_risk
        else f" Assigned Priority {item.priority} ({priority_cat})."
    )
    explanation_text = (
        f"{item.due_item} is {item.status.replace('_', ' ')}{due_clause} under rule "
        f"{item.rule_id} ({item.source_section}).{risk_clause} Clinician/ASHA review required."
    )

    return {
        "priority_category": priority_cat,
        "rule_id": item.rule_id,
        "rule_version": VIS_RULE_VERSION,
        "rule_approval_status": VIS_RULE_APPROVAL_STATUS,
        "requires_human_review": VIS_REQUIRES_HUMAN_REVIEW,
        "human_readable_explanation": explanation_text,
        "triggering_facts": facts,
        "source_record_ids": {
            "member_id": item.member_id,
            "household_id": item.household_id,
            "asha_id": item.asha_id,
            "visit_key": visit_key,
        },
        "protocol_section_ids": [item.source_section],
        "evaluation_timestamp": evaluated_at_iso or f"{evaluation_date_iso}T00:00:00Z",
    }


def extract_member_data_quality_flags(
    member_row: Mapping[str, Any],
    member_audit_events: Iterable[Mapping[str, Any]],
    reference_date_iso: str,
) -> List[Dict[str, Any]]:
    """Extract diagnostic operational data-quality flags without altering clinical rules."""
    mid = str(_get(member_row, "member_id", ""))
    flags: List[Dict[str, Any]] = []
    seen = set()

    def add_flag(
        flag_type: str,
        field: str,
        message: str,
        raw_value: Any = None,
        severity: str = "warning",
    ) -> None:
        raw_str = "" if raw_value is None else str(raw_value)
        dedup_key = (flag_type, field, raw_str)
        if dedup_key in seen:
            return
        seen.add(dedup_key)
        flags.append(
            {
                "flag_type": flag_type,
                "field": field,
                "severity": severity,
                "message": message,
                "raw_value": raw_str or None,
                "source_record_id": mid,
                "clinical_danger_override": False,
            }
        )

    # 1. Surface cleaning & normalization audit events cleanly
    for ev in member_audit_events:
        cat = str(ev.get("category", ""))
        action = str(ev.get("action", ""))
        col = str(ev.get("column", ""))
        raw = ev.get("raw_value", "")
        details = str(ev.get("details", ""))

        if action == "clear_invalid_date":
            add_flag("INVALID_DATE", col, f"Invalid date in '{col}': {details}", raw)
        elif action == "missing_dose_date":
            add_flag(
                "MISSING_REQUIRED_DATE",
                col,
                f"Recorded dose in '{col}' is missing administration date",
                raw,
            )
        elif cat == "deduplicated":
            add_flag(
                "DUPLICATE_OPERATIONAL_RECORD",
                col,
                f"Duplicate operational token collapsed in '{col}'",
                raw,
                "info",
            )
        elif cat in ("unknown_code", "placeholder_unrecorded") or action in (
            "clear_invalid_bp",
            "clear_invalid_number",
            "clear_unexpected_flag",
            "clear_unexpected_code",
        ):
            add_flag(
                "UNVERIFIED_VALUE",
                col,
                f"Unverified or placeholder value in '{col}': {details}",
                raw,
            )
        elif action == "flag_inverted_bp":
            add_flag(
                "CONFLICTING_RECORD",
                col,
                f"Conflicting blood pressure reading in '{col}' (systolic <= diastolic)",
                raw,
            )
        elif cat == "mapping_mismatch":
            add_flag(
                "MISSING_REFERENCE",
                col,
                f"Mapping inconsistency in '{col}': {details}",
                raw,
            )

    # 2. Structural missing references & chronological/biological checks (never overwrites source)
    if not str(_get(member_row, "household_id", "")).strip():
        add_flag(
            "MISSING_REFERENCE",
            "household_id",
            "Missing household_id reference on member record",
        )
    if not str(_get(member_row, "asha_id", "")).strip():
        add_flag("MISSING_REFERENCE", "asha_id", "Missing assigned asha_id on member record")

    dob_iso = _iso_str(_get(member_row, "dob_date"))
    if not dob_iso:
        add_flag(
            "MISSING_REQUIRED_DATE",
            "dob",
            "Missing or invalid date of birth prevents age-based VIS checks",
            _get(member_row, "dob"),
        )
    elif dob_iso > reference_date_iso:
        add_flag(
            "INVALID_DATE",
            "dob",
            f"Date of birth ({dob_iso}) is after operational date ({reference_date_iso})",
            dob_iso,
        )

    sex = str(_get(member_row, "sex", "")).strip().upper()
    preg = str(_get(member_row, "pregnant_clean", "")).strip().upper()
    lmp_iso = _iso_str(_get(member_row, "lmp_date_parsed"))
    edd_iso = _iso_str(_get(member_row, "edd_date_parsed"))

    if preg == "Y":
        if sex == "M":
            add_flag(
                "CONFLICTING_RECORD",
                "pregnant",
                "Member marked pregnant='Y' while sex='M'",
                "Y/M",
            )
        if not lmp_iso:
            add_flag(
                "MISSING_REQUIRED_DATE",
                "lmp_date",
                "Pregnant member is missing LMP date needed for ANC scheduling",
            )
        if lmp_iso and edd_iso and lmp_iso > edd_iso:
            add_flag(
                "CONFLICTING_RECORD",
                "edd",
                f"EDD ({edd_iso}) precedes LMP date ({lmp_iso})",
                f"{lmp_iso}->{edd_iso}",
            )

    ncd = str(_get(member_row, "ncd_condition_clean", "")).strip().upper()
    if "HTN" in ncd and not _iso_str(_get(member_row, "last_bp_check_date_parsed")):
        add_flag(
            "MISSING_REQUIRED_DATE",
            "last_bp_check_date",
            "Hypertension record missing last BP check date",
        )
    if "DM" in ncd and not _iso_str(_get(member_row, "last_sugar_check_date_parsed")):
        add_flag(
            "MISSING_REQUIRED_DATE",
            "last_sugar_check_date",
            "Diabetes record missing last blood sugar check date",
        )

    return flags
