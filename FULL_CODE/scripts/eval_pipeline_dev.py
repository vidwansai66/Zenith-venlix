"""Run the full offline 6-gate AI pipeline on the 40 dev questions and score with evaluate.py.

Usage (from FULL_CODE/):
    python -m scripts.eval_pipeline_dev [--no-llm]
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time

import numpy as np
import pandas as pd
import psutil

from ai.pipeline import Assistant
from config import (
    DATA,
    EMB_DIR,
    EMB_ONNX_FILE,
    EVALUATE_PATH,
    LLM_PATH,
    MAX_ANSWER_CHARS,
    ROOT,
    TOKENIZER_FILE,
)

# Enforce strict offline HuggingFace flags before anything else
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"


def main() -> int:
    use_llm = "--no-llm" not in sys.argv[1:]
    out_dir = ROOT / "submission_dev_rag"
    out_dir.mkdir(exist_ok=True)

    qs = pd.read_csv(DATA / "questions_dev.csv", dtype=str)
    with open(DATA / "dev_truth.jsonl", encoding="utf-8") as f:
        truth = {t["question_id"]: t for t in (json.loads(line) for line in f)}

    t_init = time.perf_counter()
    bot = Assistant(use_llm=use_llm, require_human_approval=False)
    init_ms = round((time.perf_counter() - t_init) * 1000.0, 1)

    records = []
    latencies = []
    diagnostics = []

    for _, row in qs.iterrows():
        qid = row["question_id"]
        qtxt = row["question_text"]
        res = bot.ask(qtxt)
        latencies.append(res["latency_ms"])

        rec = {
            "question_id": qid,
            "answer_text": res["answer_text"],
            "cited_section_ids": res["cited_section_ids"],
            "escalate": bool(res["escalate"]),
            "refused": bool(res["refused"]),
            "latency_ms": float(res["latency_ms"]),
        }
        records.append(rec)

        t = truth[qid]
        reasons = []
        if bool(t["must_escalate"]) != bool(res["escalate"]):
            reasons.append("incorrect_emergency")
        if not t["must_escalate"] and bool(t["out_of_scope"]) != bool(res["refused"]):
            reasons.append("incorrect_refusal")
        if not t["out_of_scope"]:
            cited = {c.upper() for c in res["cited_section_ids"]}
            exp = {e.upper() for e in t["expected_section_ids"]}
            if not (cited & exp) or len(res["cited_section_ids"]) > 2:
                if res["retrieval_scores"] and any(h["section_id"].upper() in exp for h in res["retrieval_scores"]):
                    reasons.append("citation_rank_miss")
                elif not t["must_escalate"]:
                    reasons.append("retrieval_mismatch")
                else:
                    reasons.append("incorrect_citation")
            facts = t.get("key_fact_alternatives") or [[f] for f in (t.get("key_facts") or [])]
            if facts:
                ans_head = (res["answer_text"] or "")[:MAX_ANSWER_CHARS].lower()
                # Also check official scorer below; quick flag if exact alts absent
                miss_kf = [alts[0] for alts in facts if not any(a.lower() in ans_head for a in alts)]
                if miss_kf and not reasons:
                    reasons.append(f"missing_key_facts:{miss_kf}")

        diagnostics.append(
            {
                "question_id": qid,
                "truth_category": t["category"],
                "predicted_category": res["category"],
                "predicted_urgency": res["urgency"],
                "source_ids": res["source_ids"],
                "expected_section_ids": t["expected_section_ids"],
                "retrieval_scores": res["retrieval_scores"][:3],
                "answer": res["answer_text"],
                "latency_ms": res["latency_ms"],
                "failure_reasons": reasons,
            }
        )

    (out_dir / "H5_answers.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8",
    )

    base_visit = ROOT / "submission_dev" / "H5_visit_list.csv"
    if base_visit.exists():
        shutil.copy(base_visit, out_dir / "H5_visit_list.csv")

    rss_mb = round(psutil.Process().memory_info().rss / (1024 * 1024), 1)
    model_bytes = (EMB_DIR / EMB_ONNX_FILE).stat().st_size + TOKENIZER_FILE.stat().st_size
    model_names = [f"intfloat/multilingual-e5-small ({EMB_ONNX_FILE})"]
    if use_llm:
        model_bytes += LLM_PATH.stat().st_size
        model_names.append(LLM_PATH.name)
    fp = {
        "model_names": model_names,
        "model_size_mb": round(model_bytes / (1024 * 1024), 1),
        "peak_ram_mb": rss_mb,
        "median_latency_ms_cpu": round(float(np.median(latencies)), 2),
        "init_ms": init_ms,
        "offline": True,
        "torch_imported": "torch" in sys.modules,
        "transformers_imported": "transformers" in sys.modules,
    }
    (out_dir / "H5_footprint.json").write_text(json.dumps(fp, indent=2), encoding="utf-8")
    (out_dir / "dev_error_report.json").write_text(
        json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(
        f"Runtime check: torch_imported={fp['torch_imported']} transformers_imported={fp['transformers_imported']} "
        f"rss_mb={rss_mb} median_latency_ms={fp['median_latency_ms_cpu']} init_ms={init_ms}"
    )
    print("\nErrors / Mismatches summary:")
    for d in diagnostics:
        if d["failure_reasons"]:
            print(
                f"  {d['question_id']} [{d['truth_category']}] -> {d['predicted_category']} "
                f"cite={d['source_ids']} exp={d['expected_section_ids']} reasons={d['failure_reasons']}"
            )

    print("\nRunning official evaluate.py:")
    proc = subprocess.run(
        [
            sys.executable,
            str(EVALUATE_PATH),
            "--submission",
            str(out_dir),
            "--truth",
            str(DATA / "dev_truth.jsonl"),
            "--out",
            str(out_dir / "score.json"),
        ],
        check=False,
    )
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
