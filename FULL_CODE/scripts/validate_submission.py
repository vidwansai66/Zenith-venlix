"""Validate H5_answers.jsonl against the official evaluate.py submission schema.

Usage (from FULL_CODE/):
    python -m scripts.validate_submission --split test
    python -m scripts.validate_submission --split dev
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import pandas as pd

from ai import danger, scope
from config import DATA, INDEX, MAX_CITATIONS, ROOT

MAX_LATENCY_MS = 1e7
EXPECTED_SPLIT_COUNTS = {"dev": 40, "test": 200}

# Exact schema sourced from evaluate.py (REQUIRED_ANSWER_KEYS).
REQUIRED_ANSWER_KEYS: dict[str, type | tuple[type, ...]] = {
    "question_id": str,
    "answer_text": str,
    "cited_section_ids": list,
    "escalate": bool,
    "refused": bool,
    "latency_ms": (int, float),
}

ALLOWED_ROUTES = frozenset(scope.CATEGORIES)
ALLOWED_URGENCIES = frozenset({None, *danger.URGENCY_ORDER.keys()})


def _resolve_path(raw: str | Path, default_base: Path) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (default_base / p)


def validate_submission_files(
    split: str,
    folder: Path | None = None,
    *,
    questions_path: Path | None = None,
    sections_path: Path | None = None,
) -> tuple[list[str], int]:
    """Validate H5_answers.jsonl and return (problems, valid_count)."""
    target_dir = (
        Path(folder) if folder is not None else (ROOT / ("submission" if split == "test" else "submission_dev"))
    )
    answers_path = target_dir / "H5_answers.jsonl"
    q_path = Path(questions_path) if questions_path else (DATA / f"questions_{split}.csv")
    sec_path = Path(sections_path) if sections_path else (INDEX / "sections.json")

    problems: list[str] = []
    if not q_path.exists():
        problems.append(f"questions file not found: {q_path}")
        return problems, 0
    if not sec_path.exists():
        problems.append(f"sections index not found: {sec_path}")
        return problems, 0
    if not answers_path.exists():
        problems.append(f"answers file not found: {answers_path}")
        return problems, 0

    qs = pd.read_csv(q_path, dtype=str).fillna("")
    if "question_id" not in qs.columns:
        problems.append(f"{q_path} is missing 'question_id' column")
        return problems, 0

    ids = [str(qid).strip() for qid in qs["question_id"].tolist()]
    expected_count = EXPECTED_SPLIT_COUNTS.get(split)
    if expected_count is not None and len(ids) != expected_count:
        problems.append(f"{q_path} has {len(ids)} question_id rows; expected {expected_count} for split {split!r}")

    known_sections = {s["id"] for s in json.loads(sec_path.read_text(encoding="utf-8"))}

    try:
        raw_text = answers_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        problems.append(f"{answers_path.name} is not valid UTF-8: {exc}")
        return problems, 0

    seen: set[str] = set()
    line_count = 0
    for lineno, raw_line in enumerate(raw_text.split("\n"), 1):
        if not raw_line.strip():
            continue
        line_count += 1
        try:
            rec: Any = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            problems.append(f"line {lineno}: invalid JSON ({exc})")
            continue

        if not isinstance(rec, dict):
            problems.append(f"line {lineno}: expected JSON object, got {type(rec).__name__}")
            continue

        missing_keys = [k for k in REQUIRED_ANSWER_KEYS if k not in rec]
        if missing_keys:
            problems.append(f"line {lineno}: missing key(s) {missing_keys}")
            continue

        qid = rec["question_id"]
        if not isinstance(qid, str) or not qid.strip():
            problems.append(f"line {lineno}: question_id must be a non-empty string")
        else:
            if qid in seen:
                problems.append(f"line {lineno}: duplicate question_id {qid!r}")
            seen.add(qid)

        if not isinstance(rec["answer_text"], str):
            problems.append(f"line {lineno}: answer_text must be a string")

        for bool_key in ("escalate", "refused"):
            if not isinstance(rec[bool_key], bool):
                problems.append(f"line {lineno}: {bool_key} is not a JSON boolean")

        if isinstance(rec["escalate"], bool) and isinstance(rec["refused"], bool):
            if rec["escalate"] and rec["refused"]:
                problems.append(f"line {lineno}: escalate and refused cannot both be true")

        cites = rec["cited_section_ids"]
        if not isinstance(cites, list) or not all(isinstance(c, str) for c in cites):
            problems.append(f"line {lineno}: cited_section_ids must be a list of strings")
        elif len(cites) > MAX_CITATIONS:
            problems.append(f"line {lineno}: cited_section_ids must have at most {MAX_CITATIONS} items")
        else:
            unknown = [c for c in cites if c not in known_sections]
            if unknown:
                problems.append(f"line {lineno}: unknown section ID(s) {unknown}")

        lat = rec["latency_ms"]
        if (
            isinstance(lat, bool)
            or not isinstance(lat, (int, float))
            or not math.isfinite(float(lat))
            or not (0.0 <= float(lat) <= MAX_LATENCY_MS)
        ):
            problems.append(f"line {lineno}: latency_ms must be a finite number in [0, {MAX_LATENCY_MS:.0f}]")

        # Optional route/category/urgency validation when present on records.
        for route_key in ("route", "category"):
            if route_key in rec and rec[route_key] not in ALLOWED_ROUTES:
                problems.append(f"line {lineno}: {route_key} {rec[route_key]!r} not in {sorted(ALLOWED_ROUTES)}")

        if "urgency" in rec:
            urg = rec["urgency"]
            if urg not in ALLOWED_URGENCIES:
                allowed = sorted(u for u in ALLOWED_URGENCIES if u is not None) + [None]
                problems.append(f"line {lineno}: urgency {urg!r} not in {allowed}")
            elif isinstance(rec["escalate"], bool):
                if rec["escalate"] and urg is None:
                    problems.append(f"line {lineno}: escalated record has null urgency")
                elif not rec["escalate"] and urg is not None:
                    problems.append(f"line {lineno}: non-escalated record has unexpected urgency {urg!r}")

    if expected_count is not None and line_count != expected_count:
        problems.append(f"expected {expected_count} answer lines for split {split!r}, found {line_count}")

    expected_set = set(ids)
    missing_ids = sorted(expected_set - seen)
    extra_ids = sorted(seen - expected_set)
    if missing_ids:
        problems.append(f"{len(missing_ids)} question IDs have no answer line (first: {missing_ids[:5]})")
    if extra_ids:
        problems.append(f"{len(extra_ids)} answer lines have unknown question IDs (first: {extra_ids[:5]})")

    return problems, len(seen)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Validate H5_answers.jsonl before evaluation.")
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--dir", help="Submission folder (relative to project root or absolute)")
    ap.add_argument("--questions", help="Optional override path to questions CSV")
    ap.add_argument("--sections", help="Optional override path to sections.json")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    folder = _resolve_path(args.dir, ROOT) if args.dir else None
    q_path = _resolve_path(args.questions, ROOT) if args.questions else None
    sec_path = _resolve_path(args.sections, ROOT) if args.sections else None

    problems, count = validate_submission_files(
        args.split,
        folder=folder,
        questions_path=q_path,
        sections_path=sec_path,
    )
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print(f"OK: {count} answers, format valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
