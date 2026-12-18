"""Tests for scripts.check_h5_package layout and submission verification."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_h5_package import run_checks


def test_check_h5_package_passes_on_repo() -> None:
    results = run_checks()
    statuses = {name: status for name, status, _ in results}
    assert all(status == "PASS" for status in statuses.values()), results


def test_check_h5_package_flags_unexpected_top_level_file(tmp_path: Path) -> None:
    # Build minimal valid tree with one stray top-level file
    (tmp_path / "README.md").write_text("# Test\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("data/\nmodels/\n.env\n*.gguf\n*.onnx\n", encoding="utf-8")
    fc = tmp_path / "FULL_CODE"
    pack = fc / "pack"
    for rel in (
        "evaluate.py",
        "download_models.py",
        "PACK_README.md",
        "baseline/baseline.py",
        "sample_submission/H5_answers.jsonl",
        "sample_submission/H5_visit_list.csv",
        "sample_submission/H5_footprint.json",
    ):
        p = pack / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x\n", encoding="utf-8")
    for rel in (
        "docs/MODELS.md",
        "docs/FRONTEND_INTEGRATION_HANDOFF.md",
        ".env.example",
        "requirements.txt",
    ):
        p = fc / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x\n", encoding="utf-8")
    (fc / "rules_bundle.json").write_text(
        json.dumps(
            {
                "approval_status": "UNAPPROVED_DRAFT",
                "approved_by": "",
                "approved_on": "",
                "rules": [],
            }
        ),
        encoding="utf-8",
    )

    sub = tmp_path / "submission"
    sub.mkdir()
    ans_lines = [
        json.dumps(
            {
                "question_id": f"Q-{i}",
                "answer_text": "Ok (ANC-1.1).",
                "cited_section_ids": ["ANC-1.1"],
                "escalate": False,
                "refused": False,
                "latency_ms": 12.5,
            }
        )
        for i in range(200)
    ]
    (sub / "H5_answers.jsonl").write_text("\n".join(ans_lines) + "\n", encoding="utf-8")
    (sub / "H5_visit_list.csv").write_text("member_id,due_item,priority\nM1,ANC-1,1\n", encoding="utf-8")
    (sub / "H5_footprint.json").write_text(
        json.dumps(
            {
                "model_names": ["m"],
                "model_size_mb": 1.0,
                "peak_ram_mb": 100.0,
                "median_latency_ms_cpu": 10.0,
                "offline": True,
            }
        ),
        encoding="utf-8",
    )

    # Stray top-level file must fail
    (tmp_path / "stray.txt").write_text("oops", encoding="utf-8")
    sec_path = tmp_path / "sections.json"
    sec_path.write_text(json.dumps([{"id": "ANC-1.1"}]), encoding="utf-8")

    results = run_checks(
        root=tmp_path,
        full_code_dir=fc,
        pack_dir=pack,
        submission_dir=sub,
        data_dir=tmp_path / "missing_data",
        sections_path=sec_path,
    )
    by_name = {name: status for name, status, _ in results}
    assert by_name["top_level_layout"] == "FAIL"
    assert by_name["answers_jsonl"] == "PASS"
    assert by_name["visit_list_csv"] == "PASS"
    assert by_name["footprint_json"] == "PASS"
