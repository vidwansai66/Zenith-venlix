"""Phase 3 CLI: Build and validate the versioned offline data package for Capacitor Android.

Reads synthetic datasets from data/ using the validated Phase 1-4 data_engine,
checks referential integrity, excludes any plaintext credentials, and outputs:
    FULL_CODE/frontend/public/offline/data_package.v1.json (git-ignored)
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from config import DATA_DIR, FULL_CODE_DIR, TODAY, TODAY_ISO, VIS_PROTOCOL_PATH
from data_engine.cleaner import clean_register
from data_engine.loader import load_ashas, load_household_register, load_households
from data_engine.visit_list import run_visit_pipeline

DEFAULT_OUTPUT = FULL_CODE_DIR / "frontend" / "public" / "offline" / "data_package.v1.json"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_offline_package(
    data_dir: Path = DATA_DIR,
    vis_path: Path = VIS_PROTOCOL_PATH,
    out_path: Path = DEFAULT_OUTPUT,
    package_version: str = "1.0.0",
) -> Dict[str, Any]:
    """Validate and package synthetic dataset + VIS protocol for offline Android import."""
    pipeline = run_visit_pipeline(data_dir=data_dir, vis_path=vis_path, today=TODAY)
    if not pipeline.spec.is_valid:
        raise ValueError("VIS protocol failed strict validation")
    if not pipeline.mapping_validation.is_valid:
        raise ValueError("Mapping validation failed")

    ashas_df = load_ashas(data_dir)
    households_df = load_households(data_dir)
    register_df = load_household_register(data_dir)
    vis_markdown = vis_path.read_text(encoding="utf-8")

    # Enforce uniqueness and cleanliness before packaging
    seen_ashas: set[str] = set()
    ashas: List[Dict[str, Any]] = []
    for _, r in ashas_df.iterrows():
        aid = str(r["asha_id"]).strip()
        if not aid or aid in seen_ashas:
            raise ValueError(f"Invalid or duplicate asha_id in package: {aid!r}")
        seen_ashas.add(aid)
        ashas.append(
            {
                "asha_id": aid,
                "asha_name": str(r["asha_name"]).strip(),
                "villages": list(r["village_list"]),
            }
        )

    seen_households: set[str] = set()
    households: List[Dict[str, Any]] = []
    for _, r in households_df.iterrows():
        hid = str(r["household_id"]).strip()
        if not hid or hid in seen_households:
            raise ValueError(f"Invalid or duplicate household_id in package: {hid!r}")
        seen_households.add(hid)
        households.append(
            {
                "household_id": hid,
                "village": str(r["village"]).strip(),
                "asha_id": str(r["asha_id"]).strip(),
                "house_no": str(r["house_no"]).strip(),
                "head_member_id": str(r["head_member_id"]).strip(),
                "head_name": str(r["head_name"]).strip(),
                "members_count": int(str(r["members_count"]).strip()),
            }
        )

    # Preserve exact register records (28 raw columns) after cleaner verification
    cleaned_df, audit = clean_register(
        register_df,
        canonical_vaccines=[v.item for v in pipeline.spec.vaccine_rules],
    )
    if audit.rejected_records:
        raise ValueError(f"Package blocked: {len(audit.rejected_records)} rejected register records")

    raw_columns = [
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
    members: List[Dict[str, str]] = []
    for _, r in cleaned_df.iterrows():
        members.append({col: str(r[col]) for col in raw_columns})

    vis_sections = [
        {
            "section_id": s.section_id,
            "group_id": s.group_id,
            "title": s.title,
            "is_block_rule": s.is_block_rule,
        }
        for s in pipeline.spec.sections.values()
    ]

    canonical_source_blob = json.dumps(
        {
            "ashas": ashas,
            "households": households,
            "members": members,
            "vis_markdown": vis_markdown,
        },
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")

    package: Dict[str, Any] = {
        "package_version": package_version,
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reference_date": TODAY_ISO,
        "synthetic_data_only": True,
        "contains_credentials": False,
        "source_checksum": _sha256_bytes(canonical_source_blob),
        "counts": {
            "ashas": len(ashas),
            "households": len(households),
            "members": len(members),
            "expected_visit_items": len(pipeline.visit_items),
        },
        "vis_protocol": {
            "document_title": pipeline.spec.document_title,
            "reference_date": pipeline.spec.reference_date,
            "section_count": len(vis_sections),
            "sections": vis_sections,
            "markdown": vis_markdown,
        },
        "ashas": ashas,
        "households": households,
        "members": members,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(package, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return package


def main() -> int:
    ap = argparse.ArgumentParser(description="Build versioned offline data package for Android APK")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    ap.add_argument("--version", default="1.0.0")
    args = ap.parse_args()

    pkg = build_offline_package(out_path=args.out, package_version=args.version)
    print(
        json.dumps(
            {
                "status": "OK",
                "out": str(args.out),
                "package_version": pkg["package_version"],
                "reference_date": pkg["reference_date"],
                "source_checksum": pkg["source_checksum"],
                "counts": pkg["counts"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
