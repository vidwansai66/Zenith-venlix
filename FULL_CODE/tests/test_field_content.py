"""Verification tests for exported offline fieldContent.json and quiz_translations.csv."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Dict, Set

from scripts.export_field_content import (
    LANGUAGES,
    OUTPUT_JSON_PATH,
    SECTIONS_JSON_PATH,
    TRANSLATIONS_CSV_PATH,
    build_field_content,
)

NUMBER_RE = re.compile(r"\d+(?:[./]\d+)?")
SEC_ID_RE = re.compile(r"\b(?:ANC|IMM|ESC|HBNC|NUT|NCD|CHD|SCP|VIS)-\d+\.\d+\b")
CODE_TOKENS = (
    "HBNC",
    "MUAC",
    "SAM",
    "SNCU",
    "NRC",
    "LMP",
    "ANC-1",
    "ANC-2",
    "ANC-3",
    "ANC-4",
    "Td-1",
    "Td-2",
    "Td-BST",
    "BCG",
    "HepB-0",
    "OPV-0",
    "OPV-1",
    "OPV-2",
    "OPV-3",
    "OPV-B",
    "Penta-1",
    "Penta-2",
    "Penta-3",
    "RVV-1",
    "RVV-2",
    "RVV-3",
    "fIPV-1",
    "fIPV-2",
    "fIPV-3",
    "PCV-1",
    "PCV-2",
    "PCV-B",
    "MR-1",
    "MR-2",
    "DPT-B1",
    "DPT-B2",
    "BP",
    "Hb",
    "TT/Td",
)


def _extract_numbers(text: str) -> Set[str]:
    return set(NUMBER_RE.findall(text))


def _extract_codes(text: str) -> Set[str]:
    found: Set[str] = set()
    for code in CODE_TOKENS:
        if re.search(rf"(?<![A-Za-z0-9-]){re.escape(code)}(?![A-Za-z0-9-])", text):
            found.add(code)
    if re.search(r'(?:"HI"|\bHI\b)', text):
        found.add("HI")
    return found


def _load_sections() -> Dict[str, str]:
    raw = json.loads(SECTIONS_JSON_PATH.read_text(encoding="utf-8"))
    return {str(s["id"]): str(s["text"]) for s in raw}


def test_field_content_matches_deterministic_export() -> None:
    committed = json.loads(OUTPUT_JSON_PATH.read_text(encoding="utf-8"))
    rebuilt = build_field_content()
    assert committed == rebuilt


def test_all_excerpts_and_section_ids_are_verbatim_in_sections_json() -> None:
    sections = _load_sections()
    data = json.loads(OUTPUT_JSON_PATH.read_text(encoding="utf-8"))

    assert data["statusLabel"] == "Protocol excerpts – draft, pending clinician review"
    assert len(data["briefMap"]) >= 25
    assert set(data["dangerSignsByGroup"].keys()) == {"pregnant", "postnatal", "newborn", "child_under_5", "ncd_adult"}

    for item_key, entries in data["briefMap"].items():
        assert entries, f"Empty briefMap entry for {item_key}"
        for entry in entries:
            sid = entry["section_id"]
            assert sid in sections, f"Unknown section_id {sid} in briefMap[{item_key}]"
            assert entry["text"] in sections[sid], f"Non-verbatim brief text in {sid}"

    for group, entries in data["dangerSignsByGroup"].items():
        assert entries, f"Empty danger group {group}"
        for entry in entries:
            sid = entry["section_id"]
            assert sid in sections, f"Unknown section_id {sid} in dangerSignsByGroup[{group}]"
            assert entry["text"] in sections[sid], f"Non-verbatim danger sign in {sid}"

    for key, entry in data["thresholds"].items():
        sid = entry["section_id"]
        assert sid in sections, f"Unknown section_id {sid} in thresholds[{key}]"
        assert entry["text"] in sections[sid], f"Non-verbatim threshold in {sid}"


def test_quiz_items_structure_uniqueness_and_translations() -> None:
    sections = _load_sections()
    data = json.loads(OUTPUT_JSON_PATH.read_text(encoding="utf-8"))
    quiz_items = data["quizItems"]
    assert len(quiz_items) >= 90

    seen_ids: Set[str] = set()
    valid_topics = {"pregnancy", "delivery", "newborn", "child", "ncd", "schedule"}

    for item in quiz_items:
        qid = item["id"]
        assert qid not in seen_ids
        seen_ids.add(qid)
        assert item["topic"] in valid_topics
        sid = item["section_id"]
        assert sid in sections

        ans_idx = item["answer_index"]
        en_opts = item["options"]["en"]
        assert isinstance(ans_idx, int)
        assert 0 <= ans_idx < len(en_opts)
        assert item["explanation"]["en"] in sections[sid]

        en_stem_nums = _extract_numbers(item["stem"]["en"])
        en_stem_codes = _extract_codes(item["stem"]["en"])
        en_stem_secs = set(SEC_ID_RE.findall(item["stem"]["en"]))

        en_opts_nums = _extract_numbers(" ".join(en_opts))
        en_opts_codes = _extract_codes(" ".join(en_opts))
        en_opts_secs = set(SEC_ID_RE.findall(" ".join(en_opts)))

        for lang in LANGUAGES:
            assert item["stem"][lang].strip(), f"Empty stem in {qid} ({lang})"
            opts = item["options"][lang]
            assert len(opts) == len(en_opts), f"Option count mismatch in {qid} ({lang})"
            assert len(set(opts)) == len(opts), f"Duplicate options in {qid} ({lang}): {opts}"
            assert item["explanation"][lang].strip(), f"Empty explanation in {qid} ({lang})"

            assert _extract_numbers(item["stem"][lang]) == en_stem_nums, (
                f"Stem numbers mismatch in {qid} ({lang}): {_extract_numbers(item['stem'][lang])} vs {en_stem_nums}"
            )
            assert _extract_codes(item["stem"][lang]) == en_stem_codes, (
                f"Stem codes mismatch in {qid} ({lang}): {_extract_codes(item['stem'][lang])} vs {en_stem_codes}"
            )
            assert set(SEC_ID_RE.findall(item["stem"][lang])) <= en_stem_secs

            joined_opts = " ".join(opts)
            assert _extract_numbers(joined_opts) == en_opts_nums, f"Option numbers mismatch in {qid} ({lang})"
            assert _extract_codes(joined_opts) == en_opts_codes, f"Option codes mismatch in {qid} ({lang})"
            assert set(SEC_ID_RE.findall(joined_opts)) <= en_opts_secs

            expl_secs = set(SEC_ID_RE.findall(item["explanation"][lang]))
            for ref in expl_secs:
                assert ref in sections, f"Unknown section ref {ref} in {qid} ({lang}) explanation"


def test_quiz_translations_csv_integrity() -> None:
    sections = _load_sections()
    with Path(TRANSLATIONS_CSV_PATH).open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 64
    for row in rows:
        assert row["status"] == "ai_assisted_pending_review"
        assert row["section_id"] in sections
        en = row["en"]
        en_nums = _extract_numbers(en)
        en_codes = _extract_codes(en)
        en_secs = set(SEC_ID_RE.findall(en))
        for lang in LANGUAGES:
            val = row[lang].strip()
            assert val, f"Missing {lang} translation for {row['item_id']}"
            assert _extract_numbers(val) == en_nums, f"CSV numbers mismatch {row['item_id']} ({lang})"
            assert _extract_codes(val) == en_codes, f"CSV codes mismatch {row['item_id']} ({lang})"
            assert set(SEC_ID_RE.findall(val)) <= en_secs
