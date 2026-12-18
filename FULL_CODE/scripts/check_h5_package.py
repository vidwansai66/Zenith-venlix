"""Verify the H5 repository layout, required pack layout, and submission bundle.

Usage (from FULL_CODE/):
    python -m scripts.check_h5_package
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import subprocess
from pathlib import Path
from typing import Callable

from config import (
    DATA_DIR,
    EVALUATE_PATH,
    FULL_CODE_DIR,
    INDEX,
    MAX_CITATIONS,
    PACK_DIR,
    ROOT,
    SAMPLE_SUBMISSION_DIR,
    SUBMISSION_DIR,
)
from scripts.validate_submission import (
    MAX_LATENCY_MS,
    REQUIRED_ANSWER_KEYS,
    validate_submission_files,
)

ALLOWED_TRACKED_TOP_LEVEL = frozenset({".gitignore", "FULL_CODE", "README.md", "submission", "LICENSE"})
IGNORED_WORKING_TOP_LEVEL = frozenset(
    {
        ".env",
        ".git",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__pycache__",
        "data",
        "debug_outputs",
        "models",
        "submission_dev",
        "submission_dev_rag",
        "venv",
    }
)
REQUIRED_PACK_FILES = (
    "evaluate.py",
    "download_models.py",
    "PACK_README.md",
    "baseline/baseline.py",
    "sample_submission/H5_answers.jsonl",
    "sample_submission/H5_visit_list.csv",
    "sample_submission/H5_footprint.json",
)
REQUIRED_FOOTPRINT_KEYS = (
    "model_names",
    "model_size_mb",
    "peak_ram_mb",
    "median_latency_ms_cpu",
    "offline",
)


def _git_tracked_top_level(root: Path) -> set[str] | None:
    """Return top-level tracked path names via git, or None if git is unavailable."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "ls-files"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return {line.split("/", 1)[0] for line in proc.stdout.splitlines() if line.strip()}


def _check_top_level_layout(root: Path) -> tuple[str, str]:
    tracked = _git_tracked_top_level(root)
    if tracked is not None:
        unexpected = sorted(tracked - ALLOWED_TRACKED_TOP_LEVEL)
        if unexpected:
            return (
                "FAIL",
                f"Unexpected tracked top-level entries: {', '.join(unexpected)}",
            )
    entries = {p.name for p in root.iterdir()}
    untracked_unexpected = sorted(entries - ALLOWED_TRACKED_TOP_LEVEL - IGNORED_WORKING_TOP_LEVEL)
    if untracked_unexpected:
        return (
            "FAIL",
            f"Unexpected top-level entries on disk: {', '.join(untracked_unexpected)}",
        )
    missing_req = sorted({"README.md", "FULL_CODE", "submission", ".gitignore"} - entries)
    if missing_req:
        return "FAIL", f"Missing required top-level entries: {', '.join(missing_req)}"
    return (
        "PASS",
        "Top-level layout contains only README.md, submission/, FULL_CODE/, and .gitignore",
    )


def _check_pack_and_docs(full_code_dir: Path, pack_dir: Path) -> tuple[str, str]:
    missing: list[str] = []
    for rel in REQUIRED_PACK_FILES:
        if not (pack_dir / rel).is_file():
            missing.append(f"FULL_CODE/pack/{rel}")
    for rel in (
        "docs/MODELS.md",
        "docs/FRONTEND_INTEGRATION_HANDOFF.md",
        ".env.example",
        "requirements.txt",
    ):
        if not (full_code_dir / rel).is_file():
            missing.append(f"FULL_CODE/{rel}")
    if missing:
        return "FAIL", f"Missing required pack/doc files: {', '.join(missing)}"
    return (
        "PASS",
        "Pack files, docs, .env.example, and requirements.txt are present under FULL_CODE/",
    )


def _check_gitignore(root: Path) -> tuple[str, str]:
    gi = root / ".gitignore"
    if not gi.is_file():
        return "FAIL", ".gitignore is missing"
    lines = {
        line.strip()
        for line in gi.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    needed = {"data/", "models/", ".env", "*.gguf", "*.onnx"}
    missing = sorted(needed - lines)
    if missing:
        return "FAIL", f".gitignore missing required rules: {', '.join(missing)}"
    if "*.csv" in lines or "*.jsonl" in lines:
        return "FAIL", ".gitignore must not ignore *.csv or *.jsonl globally"
    return (
        "PASS",
        ".gitignore excludes data/, models/, .env, and model weights while keeping submission files tracked",
    )


def _check_answers_jsonl(submission_dir: Path, data_dir: Path, sections_path: Path) -> tuple[str, str]:
    ans_path = submission_dir / "H5_answers.jsonl"
    if not ans_path.is_file():
        return "FAIL", f"Missing {ans_path}"
    try:
        lines = [ln for ln in ans_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except UnicodeDecodeError as exc:
        return "FAIL", f"H5_answers.jsonl is not valid UTF-8: {exc}"
    if len(lines) != 200:
        return "FAIL", f"H5_answers.jsonl has {len(lines)} lines; expected 200"

    known_sections: set[str] = set()
    if sections_path.is_file():
        known_sections = {s["id"] for s in json.loads(sections_path.read_text(encoding="utf-8"))}

    seen_ids: set[str] = set()
    for idx, line in enumerate(lines, start=1):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            return "FAIL", f"H5_answers.jsonl line {idx} invalid JSON: {exc}"
        for key, typ in REQUIRED_ANSWER_KEYS.items():
            if key not in obj or not isinstance(obj[key], typ):
                return "FAIL", f"H5_answers.jsonl line {idx} missing or invalid {key!r}"
        if (
            isinstance(obj["latency_ms"], bool)
            or not math.isfinite(float(obj["latency_ms"]))
            or not (0 <= float(obj["latency_ms"]) <= MAX_LATENCY_MS)
        ):
            return "FAIL", f"H5_answers.jsonl line {idx} invalid latency_ms"
        qid = obj["question_id"].strip()
        if not qid or qid in seen_ids:
            return "FAIL", f"H5_answers.jsonl line {idx} duplicate/empty question_id"
        seen_ids.add(qid)
        cites = obj["cited_section_ids"]
        if len(cites) > MAX_CITATIONS:
            return (
                "FAIL",
                f"H5_answers.jsonl line {idx} cites {len(cites)} > {MAX_CITATIONS}",
            )
        if known_sections and any(c not in known_sections for c in cites):
            return "FAIL", f"H5_answers.jsonl line {idx} cites unknown section"

    q_test = data_dir / "questions_test.csv"
    if q_test.is_file():
        problems, valid_count = validate_submission_files(
            "test",
            folder=submission_dir,
            questions_path=q_test,
            sections_path=sections_path,
        )
        if problems:
            return (
                "FAIL",
                f"H5_answers.jsonl failed question-ID validation: {problems[0]}",
            )
        return (
            "PASS",
            f"H5_answers.jsonl valid ({valid_count}/200 records matched questions_test.csv)",
        )
    return (
        "PASS",
        "H5_answers.jsonl schema valid (200/200 records; questions_test.csv absent in fresh clone)",
    )


def _check_visit_list_csv(submission_dir: Path) -> tuple[str, str]:
    csv_path = submission_dir / "H5_visit_list.csv"
    if not csv_path.is_file():
        return "FAIL", f"Missing {csv_path}"
    try:
        raw = csv_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return "FAIL", f"H5_visit_list.csv is not valid UTF-8: {exc}"
    rows = list(csv.reader(raw.splitlines()))
    if not rows or rows[0] != ["member_id", "due_item", "priority"]:
        return (
            "FAIL",
            f"H5_visit_list.csv header mismatch: {rows[0] if rows else 'empty'}",
        )
    seen: set[tuple[str, str]] = set()
    for idx, row in enumerate(rows[1:], start=2):
        if len(row) != 3:
            return "FAIL", f"H5_visit_list.csv row {idx} does not have 3 columns"
        mid, item, prio = row[0].strip(), row[1].strip().lower(), row[2].strip()
        if not mid or not item:
            return (
                "FAIL",
                f"H5_visit_list.csv row {idx} has empty member_id or due_item",
            )
        if prio not in {"1", "2", "3"}:
            return "FAIL", f"H5_visit_list.csv row {idx} invalid priority {prio!r}"
        key = (mid, item)
        if key in seen:
            return "FAIL", f"H5_visit_list.csv duplicate key {key}"
        seen.add(key)
    return (
        "PASS",
        f"H5_visit_list.csv valid ({len(rows) - 1} rows, exact header, valid priorities)",
    )


def _check_footprint_json(submission_dir: Path) -> tuple[str, str]:
    fp_path = submission_dir / "H5_footprint.json"
    if not fp_path.is_file():
        return "FAIL", f"Missing {fp_path}"
    try:
        data = json.loads(fp_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return "FAIL", f"H5_footprint.json invalid: {exc}"
    missing = [k for k in REQUIRED_FOOTPRINT_KEYS if k not in data]
    if missing:
        return "FAIL", f"H5_footprint.json missing keys: {', '.join(missing)}"
    if data.get("offline") is not True:
        return "FAIL", "H5_footprint.json must declare offline=true"
    return (
        "PASS",
        f"H5_footprint.json valid (model_size_mb={data['model_size_mb']}, peak_ram_mb={data['peak_ram_mb']})",
    )


def _check_rules_bundle(full_code_dir: Path) -> tuple[str, str]:
    bundle_path = full_code_dir / "rules_bundle.json"
    if not bundle_path.is_file():
        return "FAIL", f"Missing {bundle_path}"
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    if bundle.get("approval_status") != "UNAPPROVED_DRAFT":
        return (
            "FAIL",
            f"rules_bundle.json approval_status must remain UNAPPROVED_DRAFT, got {bundle.get('approval_status')!r}",
        )
    if bundle.get("approved_by") or bundle.get("approved_on"):
        return (
            "FAIL",
            "rules_bundle.json clinical approval fields must remain blank until clinician sign-off",
        )
    return (
        "PASS",
        f"rules_bundle.json valid ({len(bundle.get('rules', []))} rules, UNAPPROVED_DRAFT)",
    )


def run_checks(
    *,
    root: Path = ROOT,
    full_code_dir: Path = FULL_CODE_DIR,
    pack_dir: Path = PACK_DIR,
    submission_dir: Path = SUBMISSION_DIR,
    data_dir: Path = DATA_DIR,
    sections_path: Path = INDEX / "sections.json",
) -> list[tuple[str, str, str]]:
    """Run all H5 package checks and return [(name, status, detail), ...]."""
    assert EVALUATE_PATH.name == "evaluate.py" and SAMPLE_SUBMISSION_DIR.name == "sample_submission"
    checks: list[tuple[str, Callable[[], tuple[str, str]]]] = [
        ("top_level_layout", lambda: _check_top_level_layout(root)),
        ("pack_and_docs", lambda: _check_pack_and_docs(full_code_dir, pack_dir)),
        ("gitignore", lambda: _check_gitignore(root)),
        (
            "answers_jsonl",
            lambda: _check_answers_jsonl(submission_dir, data_dir, sections_path),
        ),
        ("visit_list_csv", lambda: _check_visit_list_csv(submission_dir)),
        ("footprint_json", lambda: _check_footprint_json(submission_dir)),
        ("rules_bundle", lambda: _check_rules_bundle(full_code_dir)),
    ]
    return [(name, *fn()) for name, fn in checks]


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify H5 repository layout and submission files.")
    ap.parse_args()
    results = run_checks()
    failed = False
    for name, status, detail in results:
        print(f"[{status}] {name}: {detail}")
        if status == "FAIL":
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
