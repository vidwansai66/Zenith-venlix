"""CLI script for Phase 5: reproducibility, edge-case audit, format check, and official evaluator run."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys

from config import (
    DATA_DIR,
    EVALUATE_PATH,
    ROOT,
    SAMPLE_SUBMISSION_DIR,
    SUBMISSION_DEV_DIR,
    TODAY_ISO,
)
from data_engine.visit_list import (
    compare_against_dev_truth,
    run_visit_pipeline,
    validate_visit_csv_format,
    write_visit_csv,
)


def main() -> None:
    # 1. Run complete pipeline twice from original inputs to verify exact determinism
    run1 = run_visit_pipeline()
    run2 = run_visit_pipeline()

    csv_path = SUBMISSION_DEV_DIR / "H5_visit_list.csv"
    write_visit_csv(run1.submission_df, csv_path)
    hash1 = hashlib.sha256(csv_path.read_bytes()).hexdigest()

    csv_check_2 = ROOT / "debug_outputs" / "phase5_repro_check.csv"
    write_visit_csv(run2.submission_df, csv_check_2)
    hash2 = hashlib.sha256(csv_check_2.read_bytes()).hexdigest()
    assert hash1 == hash2, "Non-deterministic visit list output between consecutive runs!"

    # 2. Validate against dev truth
    dev_cmp = compare_against_dev_truth(run1.debug_df)

    # 3. Inspect real dataset edge-case coverage
    dbg = run1.debug_df
    reg = run1.enriched_register
    items_per_member = dbg.groupby("member_id").size()
    items_per_hh = dbg.groupby("household_id")["member_id"].nunique()
    members_with_items = set(dbg["member_id"])
    members_without_items = len(reg) - len(members_with_items)
    high_risk_members_with_multiple = dbg[dbg["is_high_risk"]].groupby("member_id").size()

    edge_case_stats = {
        "total_register_members": len(reg),
        "members_with_due_items": len(members_with_items),
        "members_with_no_eligible_visits": members_without_items,
        "members_with_multiple_items": int((items_per_member > 1).sum()),
        "max_items_single_member": int(items_per_member.max()),
        "households_with_multiple_due_members": int((items_per_hh > 1).sum()),
        "high_risk_members_with_multiple_items": int((high_risk_members_with_multiple > 1).sum()),
        "sample_multi_item_members": [
            {
                "member_id": mid,
                "items": dbg[dbg["member_id"] == mid][["due_item", "priority", "status", "rule_id"]].to_dict("records"),
            }
            for mid in items_per_member[items_per_member > 1].index[:3]
        ],
    }

    # 4. Validate strict submission format of submission_dev/H5_visit_list.csv
    format_check = validate_visit_csv_format(csv_path, run1.spec, valid_member_ids=set(reg["member_id"]))

    # 5. Run official evaluate.py using isolated sample_submission/H5_answers.jsonl in submission_dev/
    # (Kept strictly separate from Akhil's AI QA module and final submission/)
    shutil.copyfile(
        SAMPLE_SUBMISSION_DIR / "H5_answers.jsonl",
        SUBMISSION_DEV_DIR / "H5_answers.jsonl",
    )
    eval_score_path = ROOT / "debug_outputs" / "phase5_eval_score.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(EVALUATE_PATH),
            "--submission",
            str(SUBMISSION_DEV_DIR),
            "--truth",
            str(DATA_DIR / "dev_truth.jsonl"),
            "--out",
            str(eval_score_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    eval_data = json.loads(eval_score_path.read_text(encoding="utf-8"))

    report = {
        "reference_date": TODAY_ISO,
        "deterministic_sha256": hash1,
        "reproducible_across_runs": hash1 == hash2,
        "full_register_rows": len(run1.submission_df),
        "dev_truth_comparison": dev_cmp,
        "edge_case_stats": edge_case_stats,
        "format_validation": format_check,
        "evaluator_visit_list_only": {
            "visit_list_file_present": eval_data["visit_list_file_present"],
            "n_visit_truth_rows": eval_data["n_visit_truth_rows"],
            "n_visit_pred_rows_in_scope": eval_data["n_visit_pred_rows_in_scope"],
            "visit_list_precision": eval_data["visit_list_precision"],
            "visit_list_recall": eval_data["visit_list_recall"],
            "visit_list_f1": eval_data["visit_list_f1"],
            "visit_priority_accuracy": eval_data["visit_priority_accuracy"],
            "visit_list_score": eval_data["visit_list_score"],
        },
        "evaluator_ai_qa_note": (
            "sample_submission/H5_answers.jsonl was used solely so evaluate.py could parse the submission folder; "
            "AI QA metrics (escalation/refusal/citation/key_facts) belong to Akhil's module and are NOT evaluated here."
        ),
    }

    out_report = ROOT / "debug_outputs" / "phase5_validation_report.json"
    out_report.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("=== OFFICIAL EVALUATOR STDOUT ===")
    print(proc.stdout)
    print("=== PHASE 5 SUMMARY ===")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
