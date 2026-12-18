"""Phase 5 tests: reproducibility, edge cases, format validator, and official evaluator check."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from config import (
    DATA_DIR,
    EVALUATE_PATH,
    SAMPLE_SUBMISSION_DIR,
    VIS_PROTOCOL_PATH,
)
from data_engine.visit_list import (
    compare_against_dev_truth,
    run_visit_pipeline,
    validate_visit_csv_format,
    write_visit_csv,
)

_SAMPLE_ANSWERS_PATH = SAMPLE_SUBMISSION_DIR / "H5_answers.jsonl"
_PIPELINE_FILES = (
    VIS_PROTOCOL_PATH,
    DATA_DIR / "ashas.csv",
    DATA_DIR / "households.csv",
    DATA_DIR / "household_register.csv",
)
_DEV_TRUTH_VISIT_FILES = (
    DATA_DIR / "dev_truth_visit_list.csv",
    DATA_DIR / "dev_truth_visit_scope.csv",
)


def _require_files(*paths: Path) -> None:
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        pytest.skip(f"Requires missing local/pack files: {', '.join(missing)}")


def test_pipeline_determinism_and_dev_truth_perfect_match():
    _require_files(*_PIPELINE_FILES, *_DEV_TRUTH_VISIT_FILES)
    r1 = run_visit_pipeline()
    r2 = run_visit_pipeline()

    assert len(r1.submission_df) == 346
    assert r1.submission_df.equals(r2.submission_df)
    assert r1.debug_df.equals(r2.debug_df)

    cmp_res = compare_against_dev_truth(r1.debug_df)
    assert cmp_res["matched_pair_count"] == 39
    assert cmp_res["exact_match_count"] == 39
    assert cmp_res["exact_match_rate"] == 1.0
    assert cmp_res["missing_expected_items"] == []
    assert cmp_res["unexpected_generated_items"] == []
    assert cmp_res["incorrect_priorities"] == []
    assert cmp_res["incorrect_statuses"] == []
    assert cmp_res["differences_by_rule_id"] == {}


def test_real_dataset_edge_cases_coverage():
    _require_files(*_PIPELINE_FILES)
    res = run_visit_pipeline()
    dbg = res.debug_df
    reg = res.enriched_register

    items_per_member = dbg.groupby("member_id").size()
    items_per_hh = dbg.groupby("household_id")["member_id"].nunique()

    # Members with multiple items, members with zero items, multi-member households
    assert (items_per_member > 1).sum() > 0
    assert len(reg) - dbg["member_id"].nunique() > 0
    assert (items_per_hh > 1).sum() > 0

    # High-risk members with overdue/due_today items must never receive priority 2 on those items
    hr_due_or_over = dbg[dbg["is_high_risk"] & dbg["status"].isin(["overdue", "due_today"])]
    assert len(hr_due_or_over) > 0
    assert set(hr_due_or_over["priority"]) == {1}

    # Any high-risk member's due_this_week item must still receive priority 3
    hr_week = dbg[dbg["is_high_risk"] & (dbg["status"] == "due_this_week")]
    if len(hr_week) > 0:
        assert set(hr_week["priority"]) == {3}


def test_submission_csv_format_validator_and_negative_cases(tmp_path):
    _require_files(*_PIPELINE_FILES)
    res = run_visit_pipeline()
    good_csv = tmp_path / "H5_visit_list.csv"
    write_visit_csv(res.submission_df, good_csv)

    chk = validate_visit_csv_format(good_csv, res.spec, valid_member_ids=set(res.enriched_register["member_id"]))
    assert chk["is_valid"] is True
    assert chk["row_count"] == 346
    assert chk["columns"] == ["member_id", "due_item", "priority"]
    assert chk["duplicate_pairs"] == 0

    # Wrong filename
    wrong_name = tmp_path / "visit_list.csv"
    write_visit_csv(res.submission_df, wrong_name)
    assert validate_visit_csv_format(wrong_name, res.spec)["is_valid"] is False

    # Extra column
    extra_col = tmp_path / "H5_visit_list.csv"
    res.debug_df[["member_id", "due_item", "priority", "status"]].to_csv(extra_col, index=False, encoding="utf-8")
    assert validate_visit_csv_format(extra_col, res.spec)["is_valid"] is False

    # Bad priority and duplicate pair
    bad_df = pd.DataFrame(
        [
            {
                "member_id": res.submission_df.iloc[0]["member_id"],
                "due_item": "ANC-1",
                "priority": 4,
            },
            {
                "member_id": res.submission_df.iloc[0]["member_id"],
                "due_item": "anc 1",
                "priority": 2,
            },
        ]
    )
    bad_df.to_csv(extra_col, index=False, encoding="utf-8")
    bad_chk = validate_visit_csv_format(extra_col, res.spec, valid_member_ids=set(res.enriched_register["member_id"]))
    assert bad_chk["is_valid"] is False
    assert any("Invalid priority" in e for e in bad_chk["errors"])
    assert any("duplicate" in e.lower() for e in bad_chk["errors"])


def test_official_evaluator_load_visit_list_and_score(tmp_path):
    _require_files(
        *_PIPELINE_FILES,
        *_DEV_TRUTH_VISIT_FILES,
        DATA_DIR / "dev_truth.jsonl",
        EVALUATE_PATH,
        _SAMPLE_ANSWERS_PATH,
    )
    res = run_visit_pipeline()
    bundle = tmp_path / "sub"
    bundle.mkdir()
    visit_p = bundle / "H5_visit_list.csv"
    write_visit_csv(res.submission_df, visit_p)
    shutil.copyfile(_SAMPLE_ANSWERS_PATH, bundle / "H5_answers.jsonl")
    score_p = tmp_path / "score.json"

    proc = subprocess.run(
        [
            sys.executable,
            str(EVALUATE_PATH),
            "--submission",
            str(bundle),
            "--truth",
            str(DATA_DIR / "dev_truth.jsonl"),
            "--out",
            str(score_p),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    score_data = json.loads(score_p.read_text(encoding="utf-8"))
    assert score_data["visit_list_f1"] == 1.0
    assert score_data["visit_priority_accuracy"] == 1.0
    assert score_data["visit_list_score"] == 1.0
    assert score_data["n_visit_truth_rows"] == 39
    assert score_data["n_visit_pred_rows_in_scope"] == 39
