"""Automated tests for scripts.run_questions and scripts.validate_submission."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

from ai.answer import Answerer
from ai.pipeline import Assistant
from ai.retrieve import RetrievalResult
from config import EVALUATE_PATH, INDEX
from scripts import run_questions, validate_submission

SECTIONS = {s["id"]: s for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}


class _StubRetriever:
    def __init__(self):
        self.by_id = SECTIONS

    def search(self, question: str, k: int = 3):
        sec = SECTIONS["ANC-1.2"]
        return [
            RetrievalResult(
                section_id="ANC-1.2",
                section_title=sec["title"],
                text=sec["text"],
                similarity=0.88,
                rrf_score=0.95,
                bm25_score=10.5,
                rank=1,
                section=sec,
            )
        ]


class _StubLLM:
    def create_chat_completion(self, messages, max_tokens=96, temperature=0):
        return {"choices": [{"message": {"content": "3rd ANC is between 28 and 34 weeks (ANC-1.2)."}}]}


def _make_stub_assistant(use_llm: bool = True) -> Assistant:
    return Assistant(
        use_llm=use_llm,
        retriever=_StubRetriever(),
        answerer=Answerer(llm=_StubLLM() if use_llm else None),
        require_human_approval=False,
    )


def _write_test_questions_csv(path: Path, n: int = 200) -> list[str]:
    sample_prompts = [
        "3rd ANC kab hota hai?",
        "pregnant woman ko fits aa rahe hai",
        "pregnant woman BP 150/90",
        "amoxicillin kitna dena hai",
        "bachche ko ORS kitna pilayen?",
    ]
    rows = [
        {
            "question_id": f"Q-TEST{i:04d}",
            "question_text": sample_prompts[i % len(sample_prompts)],
        }
        for i in range(n)
    ]
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")
    return [r["question_id"] for r in rows]


def _load_official_evaluate():
    eval_path = EVALUATE_PATH
    if not eval_path.exists():
        return None
    spec = importlib.util.spec_from_file_location("official_evaluate", eval_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_run_questions_and_validate_submission_200_end_to_end(tmp_path: Path):
    q_csv = tmp_path / "questions_test.csv"
    out_dir = tmp_path / "submission"
    expected_ids = _write_test_questions_csv(q_csv, n=200)

    out_file, count = run_questions.generate_answers(
        "test",
        out_dir=out_dir,
        use_llm=True,
        questions_path=q_csv,
        assistant_factory=_make_stub_assistant,
    )
    assert count == 200
    assert out_file == out_dir / "H5_answers.jsonl"
    raw = out_file.read_bytes()
    assert b"\r\n" not in raw

    lines = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    assert len(lines) == 200
    assert [row["question_id"] for row in lines] == expected_ids

    # Verify real emergency / refusal / clarification / in-scope behavior preserved
    assert lines[0]["cited_section_ids"] == ["ANC-1.2"]
    assert lines[0]["escalate"] is False and lines[0]["refused"] is False
    assert lines[1]["escalate"] is True and lines[1]["refused"] is False
    assert lines[2]["escalate"] is True and "ESC-2.3" in lines[2]["cited_section_ids"]
    assert lines[3]["refused"] is True and lines[3]["escalate"] is False
    assert lines[4]["cited_section_ids"] == ["CHD-1.2"]

    problems, valid_count = validate_submission.validate_submission_files(
        "test",
        folder=out_dir,
        questions_path=q_csv,
        sections_path=INDEX / "sections.json",
    )
    assert problems == []
    assert valid_count == 200

    # Cross-check with official evaluate.py loader when available in repo root
    official_eval = _load_official_evaluate()
    if official_eval is not None:
        loaded = official_eval.load_answers(out_file)
        assert len(loaded) == 200


def test_cli_main_entrypoints(tmp_path: Path, monkeypatch, capsys):
    q_csv = tmp_path / "questions_test.csv"
    out_dir = tmp_path / "sub_cli"
    _write_test_questions_csv(q_csv, n=200)

    monkeypatch.setattr(run_questions, "Assistant", _make_stub_assistant)
    rc_gen = run_questions.main(
        [
            "--split",
            "test",
            "--no-llm",
            "--out",
            str(out_dir),
            "--questions",
            str(q_csv),
        ]
    )
    assert rc_gen == 0
    captured = capsys.readouterr()
    assert "wrote 200 answers" in captured.out

    rc_val = validate_submission.main(
        [
            "--split",
            "test",
            "--dir",
            str(out_dir),
            "--questions",
            str(q_csv),
            "--sections",
            str(INDEX / "sections.json"),
        ]
    )
    assert rc_val == 0
    captured_val = capsys.readouterr()
    assert "OK: 200 answers, format valid" in captured_val.out


def test_run_questions_fails_cleanly_without_data_or_on_bad_route(tmp_path: Path, capsys):
    missing = tmp_path / "does_not_exist.csv"
    rc = run_questions.main(["--split", "test", "--questions", str(missing)])
    assert rc == 1
    assert "Questions file not found" in capsys.readouterr().err

    q_csv = tmp_path / "questions_test.csv"
    _write_test_questions_csv(q_csv, n=200)

    class _BadRouteBot:
        def ask(self, _q: str):
            return {
                "category": "INVALID_ROUTE",
                "urgency": None,
                "answer_text": "x",
                "cited_section_ids": ["ANC-1.2"],
                "escalate": False,
                "refused": False,
                "latency_ms": 1.0,
            }

    with pytest.raises(ValueError, match="invalid pipeline category/route"):
        run_questions.generate_answers(
            "test",
            out_dir=tmp_path / "out_bad",
            questions_path=q_csv,
            assistant_factory=lambda use_llm=True: _BadRouteBot(),
        )


def test_validate_submission_rejects_schema_and_route_urgency_violations(
    tmp_path: Path,
):
    q_csv = tmp_path / "questions_test.csv"
    qids = _write_test_questions_csv(q_csv, n=200)
    sub_dir = tmp_path / "bad_sub"
    sub_dir.mkdir()

    def _valid_row(qid: str) -> dict:
        return {
            "question_id": qid,
            "answer_text": "3rd ANC is between 28 and 34 weeks (ANC-1.2).",
            "cited_section_ids": ["ANC-1.2"],
            "escalate": False,
            "refused": False,
            "latency_ms": 12.5,
        }

    # Test wrong count (199 rows), duplicate ID, unknown section, bad bool, bad latency, bad route/urgency
    rows = [_valid_row(qid) for qid in qids[:199]]
    rows[1] = dict(rows[1], question_id=qids[0])  # duplicate + missing qids[1] + missing qids[199]
    rows[2] = dict(rows[2], escalate="false")  # wrong bool type
    rows[3] = dict(rows[3], cited_section_ids=["ANC-1.2", "ANC-1.1", "ANC-2.1"])  # > 2 cites
    rows[4] = dict(rows[4], cited_section_ids=["NOPE-9.9"])  # unknown section
    rows[5] = dict(rows[5], latency_ms=True)  # bool is not valid float latency
    rows[6] = dict(rows[6], escalate=True, refused=True)  # mutually inconsistent
    rows[7] = dict(rows[7], route="MADE_UP_ROUTE", urgency="CHILL")  # invalid route/urgency
    rows[8] = dict(rows[8], escalate=False, urgency="IMMEDIATE_108")  # urgency mismatch

    (sub_dir / "H5_answers.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n",
        encoding="utf-8",
    )

    problems, _ = validate_submission.validate_submission_files(
        "test",
        folder=sub_dir,
        questions_path=q_csv,
        sections_path=INDEX / "sections.json",
    )
    joined = "\n".join(problems)
    assert "duplicate question_id" in joined
    assert "escalate is not a JSON boolean" in joined
    assert "at most 2 items" in joined
    assert "unknown section ID(s)" in joined
    assert "latency_ms must be a finite number" in joined
    assert "escalate and refused cannot both be true" in joined
    assert "route 'MADE_UP_ROUTE'" in joined
    assert "urgency 'CHILL'" in joined
    assert "non-escalated record has unexpected urgency" in joined
    assert "expected 200 answer lines" in joined
    assert "question IDs have no answer line" in joined
