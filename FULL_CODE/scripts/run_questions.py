"""Generate H5_answers.jsonl for dev or test questions using the offline AI pipeline.

Usage (from FULL_CODE/):
    python -m scripts.run_questions --split test
    python -m scripts.run_questions --split dev --no-llm --out submission_dev_lite
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

# Enforce offline Hugging Face environment before loading pipeline components.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import pandas as pd

from ai import danger, scope
from ai.pipeline import Assistant
from config import DATA, MAX_CITATIONS, ROOT

ALLOWED_ROUTES = frozenset(scope.CATEGORIES)
ALLOWED_URGENCIES = frozenset({None, *danger.URGENCY_ORDER.keys()})
EXPECTED_SPLIT_COUNTS = {"dev": 40, "test": 200}


def _resolve_path(raw: str | Path, default_base: Path) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (default_base / p)


def _validate_assistant_output(qid: str, res: dict[str, Any]) -> None:
    route = res.get("category")
    if route not in ALLOWED_ROUTES:
        raise ValueError(f"{qid}: invalid pipeline category/route {route!r}")
    urgency = res.get("urgency")
    if urgency not in ALLOWED_URGENCIES:
        raise ValueError(f"{qid}: invalid pipeline urgency {urgency!r}")
    escalate = res.get("escalate")
    refused = res.get("refused")
    if not isinstance(escalate, bool) or not isinstance(refused, bool):
        raise ValueError(f"{qid}: escalate and refused must be booleans")
    if escalate and urgency is None:
        raise ValueError(f"{qid}: escalated answer missing urgency level")
    if not escalate and urgency is not None:
        raise ValueError(f"{qid}: non-escalated answer has unexpected urgency {urgency!r}")


def format_answer_record(qid: str, res: dict[str, Any]) -> dict[str, Any]:
    """Convert an Assistant.ask() result into the official H5_answers.jsonl record."""
    _validate_assistant_output(qid, res)
    cited = res.get("cited_section_ids") or []
    return {
        "question_id": str(qid),
        "answer_text": str(res["answer_text"]),
        "cited_section_ids": [str(c) for c in list(cited)[:MAX_CITATIONS]],
        "escalate": bool(res["escalate"]),
        "refused": bool(res["refused"]),
        "latency_ms": float(res["latency_ms"]),
    }


def generate_answers(
    split: str,
    out_dir: Path | None = None,
    *,
    use_llm: bool = True,
    questions_path: Path | None = None,
    assistant_factory: Callable[..., Any] | None = None,
) -> tuple[Path, int]:
    """Run the offline Assistant over every question in the requested split."""
    q_path = Path(questions_path) if questions_path else (DATA / f"questions_{split}.csv")
    if not q_path.exists():
        raise FileNotFoundError(f"Questions file not found: {q_path}. Populate data/ before running --split {split}.")

    qs = pd.read_csv(q_path, dtype=str).fillna("")
    required_cols = {"question_id", "question_text"}
    missing_cols = required_cols - set(qs.columns)
    if missing_cols:
        raise ValueError(f"{q_path} is missing column(s): {sorted(missing_cols)}")

    qids = [str(q).strip() for q in qs["question_id"].tolist()]
    if any(not qid for qid in qids):
        raise ValueError(f"{q_path} contains blank question_id values")
    if len(set(qids)) != len(qids):
        raise ValueError(f"{q_path} contains duplicate question_id values")

    expected_n = EXPECTED_SPLIT_COUNTS.get(split)
    if expected_n is not None and len(qs) != expected_n:
        raise ValueError(f"{q_path} has {len(qs)} rows; expected {expected_n} for split {split!r}.")

    target_dir = (
        Path(out_dir) if out_dir is not None else (ROOT / ("submission" if split == "test" else "submission_dev"))
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    out_file = target_dir / "H5_answers.jsonl"

    factory = assistant_factory or Assistant
    bot = factory(use_llm=use_llm)
    bot.ask("ANC kab hota hai?")  # warm up before measuring per-question latency

    records = []
    for _, row in qs.iterrows():
        qid = str(row["question_id"]).strip()
        qtext = str(row["question_text"])
        res = bot.ask(qtext)
        records.append(format_answer_record(qid, res))

    with open(out_file, "w", encoding="utf-8", newline="\n") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    return out_file, len(records)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Generate H5_answers.jsonl for a split.")
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--out", help="Output folder (relative to project root or absolute)")
    ap.add_argument("--no-llm", action="store_true", help="Run without local GGUF LLM")
    ap.add_argument("--questions", help="Optional override path to questions CSV")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    out_dir = _resolve_path(args.out, ROOT) if args.out else None
    q_path = _resolve_path(args.questions, ROOT) if args.questions else None
    try:
        out_file, count = generate_answers(
            args.split,
            out_dir=out_dir,
            use_llm=not args.no_llm,
            questions_path=q_path,
        )
    except (FileNotFoundError, ValueError, RuntimeError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"wrote {count} answers to {out_file.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
