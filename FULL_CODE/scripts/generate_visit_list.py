"""Production CLI to generate and validate submission/H5_visit_list.csv.

Writes to a temporary staging file first, verifies format, schema, uniqueness, VIS item codes,
official evaluate.load_visit_list compatibility, and dev-truth parity before writing the
final submission/H5_visit_list.csv. Does not modify H5_answers.jsonl or H5_footprint.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from config import PACK_DIR, ROOT, SUBMISSION_DIR, TODAY_ISO
from data_engine.visit_list import (
    compare_against_dev_truth,
    run_visit_pipeline,
    validate_visit_csv_format,
    write_visit_csv,
)


def generate_production_visit_list(out_dir: Path = SUBMISSION_DIR) -> dict:
    """Run the validated VIS pipeline, stage & verify CSV, then publish to out_dir/H5_visit_list.csv."""
    result = run_visit_pipeline()

    # 1. Verify dev truth exact match before publishing
    dev_cmp = compare_against_dev_truth(result.debug_df)
    if dev_cmp["exact_match_rate"] != 1.0 or dev_cmp["missing_expected_items"] or dev_cmp["unexpected_generated_items"]:
        raise RuntimeError(f"Refusing to publish: dev-truth check failed: {dev_cmp}")

    # 2. Stage to debug_outputs/ and run strict format + evaluate.load_visit_list validation
    stage_dir = ROOT / "debug_outputs" / "staging_submission"
    stage_csv = stage_dir / "H5_visit_list.csv"
    write_visit_csv(result.submission_df, stage_csv)

    fmt = validate_visit_csv_format(
        stage_csv,
        result.spec,
        valid_member_ids=set(result.enriched_register["member_id"]),
    )
    if not fmt["is_valid"]:
        raise RuntimeError(f"Staged CSV failed format validation: {fmt['errors']}")

    # Confirm official evaluate.py's load_visit_list accepts the staged CSV without FormatError
    sys.path.insert(0, str(PACK_DIR))
    import evaluate  # noqa: E402

    loaded = evaluate.load_visit_list(stage_csv)
    if loaded is None or len(loaded) != len(result.submission_df):
        raise RuntimeError("evaluate.load_visit_list returned unexpected result")

    # 3. Publish only H5_visit_list.csv into out_dir (leave any other team files untouched)
    final_csv = out_dir / "H5_visit_list.csv"
    write_visit_csv(result.submission_df, final_csv)
    final_fmt = validate_visit_csv_format(
        final_csv,
        result.spec,
        valid_member_ids=set(result.enriched_register["member_id"]),
    )
    if not final_fmt["is_valid"]:
        raise RuntimeError(f"Final CSV failed post-write validation: {final_fmt['errors']}")

    sha256 = hashlib.sha256(final_csv.read_bytes()).hexdigest()
    return {
        "status": "PUBLISHED",
        "reference_date": TODAY_ISO,
        "output_path": str(final_csv),
        "sha256": sha256,
        "dev_exact_match_rate": dev_cmp["exact_match_rate"],
        "format_validation": final_fmt,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate and validate H5_visit_list.csv")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=SUBMISSION_DIR,
        help="Target directory (default: submission/)",
    )
    args = parser.parse_args()
    summary = generate_production_visit_list(out_dir=args.out_dir)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
