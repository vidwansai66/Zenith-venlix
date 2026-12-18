"""Every danger rule and threshold must trace back to real protocol text.
Needs the index: run `python -m ai.build_index` first."""

import json
import re

from ai.danger_rules import RULES, THRESHOLDS
from config import INDEX

SECTIONS = {s["id"]: s for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}


def norm(text):
    return re.sub(r"[\s*_`]+", " ", text).strip().lower()


def section_text(leaf):
    s = SECTIONS[leaf]
    return norm(s["title"] + " " + s["text"])


def test_every_rule_cites_a_real_leaf_and_quote():
    for r in RULES:
        assert r["id"] in SECTIONS, f"{r['id']} is not a leaf section in data/protocols"
        assert SECTIONS[r["id"]]["doc"] == r["source_doc"], (
            f"{r['id']}: source_doc should be {SECTIONS[r['id']]['doc']}"
        )
        assert norm(r["quote"]) in section_text(r["id"]), f"{r['id']}: quote not found in that section"


def test_every_threshold_is_quoted_from_its_leaf():
    for key, t in THRESHOLDS.items():
        if t is None:
            continue
        assert t["leaf"] in SECTIONS, f"threshold {key}: unknown leaf {t['leaf']}"
        assert norm(t["quote"]) in section_text(t["leaf"]), f"threshold {key}: quote not in {t['leaf']}"
        numbers = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", t["quote"])]
        assert float(t["value"]) in numbers, f"threshold {key}: value {t['value']} is not in its quote"
