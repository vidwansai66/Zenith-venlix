"""Export emergency danger rules, scope/refusal rules, and bilingual glossary as an offline JSON bundle.

Usage (from FULL_CODE/):
    python -m scripts.export_rules           # requires human APPROVED_BY & APPROVED_ON
    python -m scripts.export_rules --draft   # exports unapproved technical bundle keeping approvals blank
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence

from ai import danger_rules, scope
from ai.glossary import GLOSSARY
from config import INDEX, ROOT


def build_bundle() -> dict:
    sections_path = INDEX / "sections.json"
    known_ids = set()
    if sections_path.exists():
        known_ids = {s["id"] for s in json.loads(sections_path.read_text(encoding="utf-8"))}

    danger_approved = bool(danger_rules.APPROVED_BY and danger_rules.APPROVED_ON)
    scope_approved = bool(scope.APPROVED_BY and scope.APPROVED_ON)

    scope_export = {
        "approved_by": scope.APPROVED_BY,
        "approved_on": scope.APPROVED_ON,
        "categories": list(scope.CATEGORIES),
        "scp_ids": scope.SCP_IDS,
        "oos_topics": scope.OOS_TOPICS,
        "in_protocol_items": sorted(scope.IN_PROTOCOL_ITEMS),
        "patterns": {
            "always_oos_drugs": scope._ALWAYS_OOS_DRUGS.pattern,
            "dose_intent": scope._DOSE_INTENT.pattern,
            "sex_determination": scope._SEX_DET.pattern,
            "diagnostic_oos": scope._DIAGNOSTIC_OOS.pattern,
            "other_disease": scope._OTHER_DISEASE.pattern,
            "repro_explicit": scope._REPRO_EXPLICIT.pattern,
            "admin_oos": scope._ADMIN_OOS.pattern,
            "unrelated_oos": scope._UNRELATED_OOS.pattern,
        },
        "redirect_message": scope.REDIRECT,
        "insufficient_message": scope.INSUFFICIENT_MSG,
        "sex_determination_message": scope.SEX_DET_MSG,
    }

    referenced_esc_ids = {r["id"] for r in danger_rules.RULES} | {t["leaf"] for t in danger_rules.THRESHOLDS.values()}
    referenced_scp_ids = set(scope.SCP_IDS.values())

    return {
        "version": "1",
        "approval_status": "APPROVED" if (danger_approved and scope_approved) else "UNAPPROVED_DRAFT",
        "approved_by": danger_rules.APPROVED_BY,
        "approved_on": danger_rules.APPROVED_ON,
        "thresholds": danger_rules.THRESHOLDS,
        "negations": sorted(danger_rules.NEGATIONS),
        "clause_breaks": danger_rules.CLAUSE_BREAKS,
        "context": danger_rules.CONTEXT,
        "rules": danger_rules.RULES,
        "scope_rules": scope_export,
        "glossary": GLOSSARY,
        "integrity": {
            "num_emergency_rules": len(danger_rules.RULES),
            "urgency_levels": sorted({r["urgency"] for r in danger_rules.RULES}),
            "num_oos_topics": len(scope.OOS_TOPICS),
            "num_in_protocol_items": len(scope.IN_PROTOCOL_ITEMS),
            "num_glossary_terms": len(GLOSSARY),
            "known_protocol_sections": len(known_ids),
            "all_rule_ids_in_index": referenced_esc_ids.issubset(known_ids) if known_ids else None,
            "all_scope_ids_in_index": referenced_scp_ids.issubset(known_ids) if known_ids else None,
            "offline": True,
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    draft = "--draft" in args
    if not draft and not (
        danger_rules.APPROVED_BY and danger_rules.APPROVED_ON and scope.APPROVED_BY and scope.APPROVED_ON
    ):
        raise SystemExit(
            "Danger/scope rules are not approved yet; export them only after human review "
            "(or pass --draft to inspect an unapproved technical bundle)."
        )
    bundle = build_bundle()
    out = ROOT / "FULL_CODE" / "rules_bundle.json"
    out.write_text(json.dumps(bundle, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(
        f"wrote {out} ({bundle['approval_status']}) with {len(danger_rules.RULES)} emergency rules "
        f"and {len(scope.OOS_TOPICS)} scope topics"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
