"""CLI script to run Phase 2 cleaning, normalization, mapping validation, and audit output."""

from __future__ import annotations

import json

from config import ROOT
from data_engine.cleaner import clean_register
from data_engine.loader import load_ashas, load_household_register, load_households
from data_engine.mapping import enrich_with_mappings, validate_mappings


def run_phase2_audit(write_debug: bool = True) -> dict:
    ashas = load_ashas()
    households = load_households()
    register = load_household_register()

    cleaned_df, audit = clean_register(register)
    mapping_result = validate_mappings(cleaned_df, households, ashas)
    enriched_df = enrich_with_mappings(cleaned_df, households, ashas)

    raw_vax_variants = len({e.raw_code for lst in register["child_vaccine_entries"] for e in lst})
    clean_vax_codes = len({code for d in cleaned_df["child_vaccines_clean"] for code in d})
    total_raw_vax_entries = sum(len(lst) for lst in register["child_vaccine_entries"])
    total_clean_vax_entries = sum(len(d) for d in cleaned_df["child_vaccines_clean"])

    raw_bp_non_empty = int((register["last_bp_reading"] != "").sum())
    clean_bp_valid = int(cleaned_df["last_bp_reading_parsed"].notna().sum())

    payload = {
        "before_after_stats": {
            "rows_input": len(register),
            "rows_output": len(enriched_df),
            "rejected_records": len(audit.rejected_records),
            "raw_vaccine_code_variants": raw_vax_variants,
            "canonical_vaccine_codes_present": clean_vax_codes,
            "raw_vaccine_entries_total": total_raw_vax_entries,
            "clean_vaccine_entries_total": total_clean_vax_entries,
            "vaccine_duplicates_collapsed": total_raw_vax_entries - total_clean_vax_entries,
            "raw_ncd_bp_non_empty": raw_bp_non_empty,
            "clean_ncd_bp_valid": clean_bp_valid,
            "ncd_bp_cleared_placeholders": raw_bp_non_empty - clean_bp_valid,
        },
        "cleaning_audit": audit.to_dict(),
        "mapping_validation": mapping_result.to_dict(),
    }

    if write_debug:
        debug_dir = ROOT / "debug_outputs"
        debug_dir.mkdir(parents=True, exist_ok=True)
        out_path = debug_dir / "phase2_cleaning_audit.json"
        out_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    return payload


def main() -> None:
    payload = run_phase2_audit(write_debug=True)
    summary_only = {
        "before_after_stats": payload["before_after_stats"],
        "cleaning_summary": payload["cleaning_audit"]["summary"],
        "mapping_summary": {k: v for k, v in payload["mapping_validation"].items() if k != "issues"},
    }
    print(json.dumps(summary_only, indent=2))


if __name__ == "__main__":
    main()
