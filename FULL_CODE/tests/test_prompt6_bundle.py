"""Tests for Prompt 6 offline rules bundle and footprint helpers."""

import json
import sys

import pytest

from config import INDEX
from scripts.export_rules import build_bundle
from scripts.export_rules import main as export_main
from scripts.footprint import peak_rss_mb


def test_rules_bundle_contents_and_approval_guard(tmp_path, monkeypatch):
    # Default export must fail cleanly while approvals remain blank.
    with pytest.raises(SystemExit, match="not approved yet"):
        export_main([])

    bundle = build_bundle()
    assert bundle["approval_status"] == "UNAPPROVED_DRAFT"
    assert bundle["approved_by"] == "" and bundle["approved_on"] == ""
    assert bundle["integrity"]["offline"] is True
    assert bundle["integrity"]["all_rule_ids_in_index"] is True
    assert bundle["integrity"]["all_scope_ids_in_index"] is True
    assert bundle["integrity"]["urgency_levels"] == ["IMMEDIATE_108", "SAME_DAY_MO"]
    from ai import danger_rules

    assert len(bundle["rules"]) == len(danger_rules.RULES) and len(bundle["rules"]) >= 62
    assert set(bundle["scope_rules"]["scp_ids"].values()) >= {"SCP-1.2", "SCP-1.3"}
    assert "dast" in bundle["glossary"]

    # Every rule preserves explicit urgency and source quote.
    secs = {s["id"] for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}
    for r in bundle["rules"]:
        assert r["id"] in secs
        assert r["urgency"] in {"IMMEDIATE_108", "SAME_DAY_MO"}
        assert r["quote"]


def test_peak_rss_and_no_heavy_runtime_imports():
    rss = peak_rss_mb()
    assert isinstance(rss, float) and rss > 10.0
    assert "torch" not in sys.modules
    assert "transformers" not in sys.modules
