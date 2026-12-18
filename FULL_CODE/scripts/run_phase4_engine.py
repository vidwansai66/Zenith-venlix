"""CLI script to run Phase 4 VIS rule engine, dev-truth comparison, and intermediate evaluator check."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys

from config import DATA_DIR, EVALUATE_PATH, ROOT, SAMPLE_SUBMISSION_DIR, TODAY_ISO
from data_engine.visit_list import (
    compare_against_dev_truth,
    run_visit_pipeline,
    write_visit_csv,
)


def main() -> None:
    result = run_visit_pipeline()

    debug_dir = ROOT / "debug_outputs"
    debug_dir.mkdir(parents=True, exist_ok=True)

    full_csv = debug_dir / "phase4_visit_list_full.csv"
    debug_csv = debug_dir / "phase4_visit_debug.csv"
    dev_cmp_json = debug_dir / "phase4_dev_comparison.json"

    write_visit_csv(result.submission_df, full_csv)
    result.debug_df.to_csv(debug_csv, index=False, encoding="utf-8")

    comparison = compare_against_dev_truth(result.debug_df)
    dev_cmp_json.write_text(json.dumps(comparison, indent=2), encoding="utf-8")

    # Run official evaluate.py on an isolated intermediate bundle in debug_outputs/
    eval_bundle = debug_dir / "phase4_eval_bundle"
    eval_bundle.mkdir(parents=True, exist_ok=True)
    write_visit_csv(result.submission_df, eval_bundle / "H5_visit_list.csv")
    shutil.copyfile(SAMPLE_SUBMISSION_DIR / "H5_answers.jsonl", eval_bundle / "H5_answers.jsonl")

    score_out = debug_dir / "phase4_eval_score.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(EVALUATE_PATH),
            "--submission",
            str(eval_bundle),
            "--truth",
            str(DATA_DIR / "dev_truth.jsonl"),
            "--out",
            str(score_out),
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    score_data = json.loads(score_out.read_text(encoding="utf-8"))
    summary = {
        "reference_date": TODAY_ISO,
        "full_register_rows_generated": len(result.submission_df),
        "full_register_unique_members_due": int(result.submission_df["member_id"].nunique()),
        "priority_counts_full": {
            str(k): int(v) for k, v in result.submission_df["priority"].value_counts().sort_index().items()
        },
        "status_counts_full": {str(k): int(v) for k, v in result.debug_df["status"].value_counts().items()},
        "top_rules_full": {str(k): int(v) for k, v in result.debug_df["rule_id"].value_counts().head(15).items()},
        "dev_comparison": comparison,
        "evaluator_visit_metrics": {
            "visit_list_precision": score_data["visit_list_precision"],
            "visit_list_recall": score_data["visit_list_recall"],
            "visit_list_f1": score_data["visit_list_f1"],
            "visit_priority_accuracy": score_data["visit_priority_accuracy"],
            "visit_list_score": score_data["visit_list_score"],
            "n_visit_truth_rows": score_data["n_visit_truth_rows"],
            "n_visit_pred_rows_in_scope": score_data["n_visit_pred_rows_in_scope"],
        },
        "intermediate_files": {
            "full_visit_csv": str(full_csv),
            "debug_csv": str(debug_csv),
            "dev_comparison_json": str(dev_cmp_json),
            "eval_score_json": str(score_out),
        },
    }
    print(proc.stdout)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
