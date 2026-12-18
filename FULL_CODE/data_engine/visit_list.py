"""Visit-list pipeline orchestration, CSV formatting, and dev-truth comparison helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from config import DATA_DIR, TODAY, VIS_PROTOCOL_PATH
from data_engine.cleaner import CleaningAuditReport, alnum_key, clean_register
from data_engine.loader import (
    load_ashas,
    load_dev_visit_truth,
    load_household_register,
    load_households,
)
from data_engine.mapping import (
    MappingValidationResult,
    enrich_with_mappings,
    validate_mappings,
)
from data_engine.rules import VisitItem, evaluate_register
from data_engine.vis_parser import VISProtocolSpec, parse_vis_protocol


@dataclass
class VisitPipelineResult:
    """Complete output of running the Phase 1-4 visit-list pipeline."""

    spec: VISProtocolSpec
    cleaning_audit: CleaningAuditReport
    mapping_validation: MappingValidationResult
    enriched_register: pd.DataFrame
    visit_items: List[VisitItem]
    submission_df: pd.DataFrame
    debug_df: pd.DataFrame


def run_visit_pipeline(
    data_dir: Path = DATA_DIR,
    vis_path: Path = VIS_PROTOCOL_PATH,
    today: date = TODAY,
) -> VisitPipelineResult:
    """Execute load -> clean -> mapping validation -> VIS parse -> rule evaluation."""
    spec = parse_vis_protocol(vis_path, strict=True)
    ashas = load_ashas(data_dir)
    households = load_households(data_dir)
    register = load_household_register(data_dir)

    canonical_vaccines = [v.item for v in spec.vaccine_rules]
    cleaned_df, audit = clean_register(register, canonical_vaccines=canonical_vaccines)
    mapping_res = validate_mappings(cleaned_df, households, ashas)
    if not mapping_res.is_valid:
        raise ValueError(f"Mapping validation failed with {len(mapping_res.issues)} issues")

    enriched_df = enrich_with_mappings(cleaned_df, households, ashas)
    visit_items = evaluate_register(enriched_df, spec, today=today)

    if visit_items:
        debug_df = pd.DataFrame([item.to_debug_dict() for item in visit_items])
        submission_df = debug_df[["member_id", "due_item", "priority"]].copy()
    else:
        debug_df = pd.DataFrame(
            columns=[
                "member_id",
                "due_item",
                "priority",
                "status",
                "due_date",
                "rule_id",
                "source_section",
                "is_high_risk",
                "household_id",
                "village",
                "asha_id",
            ]
        )
        submission_df = pd.DataFrame(columns=["member_id", "due_item", "priority"])

    return VisitPipelineResult(
        spec=spec,
        cleaning_audit=audit,
        mapping_validation=mapping_res,
        enriched_register=enriched_df,
        visit_items=visit_items,
        submission_df=submission_df,
        debug_df=debug_df,
    )


def write_visit_csv(df: pd.DataFrame, path: Path) -> Path:
    """Write strictly-formatted UTF-8 CSV containing only member_id,due_item,priority."""
    expected_cols = ["member_id", "due_item", "priority"]
    out = df[expected_cols].copy()
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False, encoding="utf-8")
    return path


def validate_visit_csv_format(
    csv_path: Path,
    spec: VISProtocolSpec,
    valid_member_ids: Optional[set[str]] = None,
) -> Dict[str, Any]:
    """Strictly validate H5_visit_list.csv against README, VIS-6.2, and evaluate.py rules."""
    errors: List[str] = []
    if not csv_path.is_file():
        return {
            "is_valid": False,
            "errors": [f"File not found: {csv_path}"],
            "row_count": 0,
        }
    if csv_path.name != "H5_visit_list.csv":
        errors.append(f"Expected filename 'H5_visit_list.csv', got {csv_path.name!r}")

    try:
        raw_text = csv_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return {
            "is_valid": False,
            "errors": [f"Not valid UTF-8: {exc}"],
            "row_count": 0,
        }

    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False, encoding="utf-8")
    expected_cols = ["member_id", "due_item", "priority"]
    if list(df.columns) != expected_cols:
        errors.append(f"Columns must be exactly {expected_cols}, got {list(df.columns)}")
        return {"is_valid": False, "errors": errors, "row_count": len(df)}

    for col in expected_cols:
        if (df[col].str.strip() == "").any():
            errors.append(f"Empty values found in column {col!r}")

    pr = pd.to_numeric(df["priority"], errors="coerce")
    if pr.isna().any() or not pr.isin([1, 2, 3]).all():
        errors.append(f"Invalid priority values: {sorted(set(df['priority']))}")

    keys = df["member_id"].str.strip() + "|" + df["due_item"].map(alnum_key)
    dup_count = int(keys.duplicated().sum())
    if dup_count:
        errors.append(f"Found {dup_count} duplicate (member_id, due_item) pairs")

    # Validate due_item codes against parsed VIS specification
    allowed_items = (
        {r.item for r in spec.anc_rules}
        | set(spec.td_rules["non_booster_items"])
        | {spec.td_rules["booster_item"]}
        | {spec.hrp_rule["item"]}
        | {r.item for r in spec.vaccine_rules}
        | {spec.muac_rule["item"]}
        | {item for items in spec.ncd_rules["condition_map"].values() for item in items}
        | {f"HBNC-D{d}" for sched in spec.hbnc_schedules.values() for d in sched.visit_days}
    )
    bad_items = sorted(set(df["due_item"]) - allowed_items)
    if bad_items:
        errors.append(f"Non-VIS due_item codes found: {bad_items}")

    if valid_member_ids is not None:
        unknown_members = sorted(set(df["member_id"]) - valid_member_ids)
        if unknown_members:
            errors.append(f"Unknown member_id(s) not in register: {unknown_members[:5]}")

    line_count = len(raw_text.splitlines())
    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "filename": csv_path.name,
        "columns": list(df.columns),
        "row_count": len(df),
        "line_count_with_header": line_count,
        "unique_members": int(df["member_id"].nunique()),
        "duplicate_pairs": dup_count,
        "priorities_present": sorted({int(x) for x in pr.dropna()}),
    }


def compare_against_dev_truth(
    debug_df: pd.DataFrame,
    data_dir: Path = DATA_DIR,
) -> Dict[str, Any]:
    """Compare generated visit list (filtered to dev_truth_visit_scope.csv) with dev_truth_visit_list.csv."""
    truth_df, scope_df = load_dev_visit_truth(data_dir)
    scope_ids = set(scope_df["member_id"].astype(str).str.strip())

    pred_scope = debug_df[debug_df["member_id"].astype(str).str.strip().isin(scope_ids)].copy()

    def make_key(member_id: str, due_item: str) -> Tuple[str, str]:
        return (str(member_id).strip(), alnum_key(due_item))

    truth_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for _, r in truth_df.iterrows():
        k = make_key(r["member_id"], r["due_item"])
        truth_map[k] = {
            "member_id": r["member_id"],
            "due_item": r["due_item"],
            "priority": int(r["priority"]),
            "status": str(r["status"]),
            "due_date": str(r["due_date"]),
        }

    pred_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for _, r in pred_scope.iterrows():
        k = make_key(r["member_id"], r["due_item"])
        pred_map[k] = {
            "member_id": r["member_id"],
            "due_item": r["due_item"],
            "priority": int(r["priority"]),
            "status": str(r["status"]),
            "due_date": str(r["due_date"]),
            "rule_id": str(r["rule_id"]),
        }

    matched_keys = set(truth_map) & set(pred_map)
    missing_keys = sorted(set(truth_map) - set(pred_map))
    unexpected_keys = sorted(set(pred_map) - set(truth_map))

    incorrect_priorities = []
    incorrect_statuses = []
    incorrect_due_dates = []
    exact_matches = 0
    diffs_by_rule: Dict[str, Dict[str, int]] = {}

    def bump_rule(rule_key: str, bucket: str) -> None:
        diffs_by_rule.setdefault(rule_key, {"missing": 0, "unexpected": 0, "priority": 0, "status": 0})
        diffs_by_rule[rule_key][bucket] += 1

    for k in sorted(matched_keys):
        t_rec = truth_map[k]
        p_rec = pred_map[k]
        ok_prio = t_rec["priority"] == p_rec["priority"]
        ok_status = t_rec["status"] == p_rec["status"]
        ok_due = t_rec["due_date"] == p_rec["due_date"]
        if ok_prio and ok_status:
            exact_matches += 1
        if not ok_prio:
            incorrect_priorities.append({"key": k, "truth": t_rec, "pred": p_rec})
            bump_rule(p_rec["rule_id"], "priority")
        if not ok_status:
            incorrect_statuses.append({"key": k, "truth": t_rec, "pred": p_rec})
            bump_rule(p_rec["rule_id"], "status")
        if not ok_due:
            incorrect_due_dates.append({"key": k, "truth": t_rec, "pred": p_rec})

    missing_items = [truth_map[k] for k in missing_keys]
    for m in missing_items:
        bump_rule(f"TRUTH:{m['due_item']}", "missing")

    unexpected_items = [pred_map[k] for k in unexpected_keys]
    for u in unexpected_items:
        bump_rule(u["rule_id"], "unexpected")

    denom = max(len(truth_map), len(pred_map))
    exact_match_rate = (exact_matches / denom) if denom else 1.0

    return {
        "scope_members_count": len(scope_ids),
        "truth_rows_count": len(truth_map),
        "pred_rows_in_scope_count": len(pred_map),
        "matched_pair_count": len(matched_keys),
        "exact_match_count": exact_matches,
        "exact_match_rate": round(exact_match_rate, 6),
        "missing_expected_items": missing_items,
        "unexpected_generated_items": unexpected_items,
        "incorrect_priorities": incorrect_priorities,
        "incorrect_statuses": incorrect_statuses,
        "incorrect_due_dates": incorrect_due_dates,
        "differences_by_rule_id": diffs_by_rule,
    }
