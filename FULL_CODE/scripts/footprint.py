"""Measure model size, peak RAM and CPU latency; writes submission/H5_footprint.json.

Usage (from FULL_CODE/):
    python -m scripts.footprint

Phone-like run (PowerShell):
    $env:H5_LLM_THREADS="2"; $env:H5_EMB_THREADS="1"; python -m scripts.footprint
"""

from __future__ import annotations

import json
import os
import platform
import statistics
import sys
import time

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import pandas as pd

from config import (
    DATA,
    EMB_DIR,
    EMB_ONNX_FILE,
    EMB_THREADS,
    INDEX,
    LLM_PATH,
    LLM_THREADS,
    ROOT,
    TOKENIZER_FILE,
)


def peak_rss_mb() -> float:
    import psutil

    info = psutil.Process().memory_info()
    if hasattr(info, "peak_wset"):  # Windows: peak working set
        return info.peak_wset / 2**20
    import resource  # Linux / macOS

    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / 2**20 if sys.platform == "darwin" else r / 1024


def main() -> int:
    t0 = time.perf_counter()
    from ai.pipeline import Assistant

    bot = Assistant(use_llm=True)
    load_ms = (time.perf_counter() - t0) * 1000.0

    questions = pd.read_csv(DATA / "questions_test.csv", dtype=str)["question_text"].tolist()
    lat = [bot.ask(q)["latency_ms"] for q in questions]

    files = {
        "llm_gguf": LLM_PATH,
        "e5_onnx": EMB_DIR / EMB_ONNX_FILE,
        "e5_tokenizer": TOKENIZER_FILE,
    }
    file_sizes_mb = {name: round(p.stat().st_size / 2**20, 2) for name, p in files.items()}
    size_mb = sum(p.stat().st_size for p in files.values()) / 2**20
    index_files = [INDEX / "faiss.index", INDEX / "sections.json"]
    index_size_mb = round(sum(p.stat().st_size for p in index_files if p.exists()) / 2**20, 2)

    footprint = {
        "model_names": [
            "Qwen2.5-0.5B-Instruct q4_k_m (GGUF)",
            f"multilingual-e5-small ONNX ({EMB_ONNX_FILE})",
        ],
        "model_size_mb": round(size_mb, 1),
        "peak_ram_mb": round(peak_rss_mb(), 1),
        "median_latency_ms_cpu": round(statistics.median(lat), 2),
        "offline": True,
    }
    (ROOT / "submission").mkdir(exist_ok=True)
    (ROOT / "submission" / "H5_footprint.json").write_text(json.dumps(footprint, indent=2) + "\n", encoding="utf-8")

    sorted_lat = sorted(lat)
    p95_idx = max(0, min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat)) - 1))
    details = {
        **footprint,
        "n_test_questions": len(lat),
        "p95_latency_ms_cpu": round(sorted_lat[p95_idx], 2),
        "mean_latency_ms_cpu": round(statistics.mean(lat), 2),
        "load_time_ms": round(load_ms, 1),
        "model_file_sizes_mb": file_sizes_mb,
        "index_size_mb": index_size_mb,
        "torch_imported": "torch" in sys.modules,
        "transformers_imported": "transformers" in sys.modules,
        "llm_threads": LLM_THREADS,
        "emb_threads": EMB_THREADS,
        "cpu": platform.processor() or platform.machine(),
        "logical_cpus": os.cpu_count(),
        "os": platform.platform(),
        "python": platform.python_version(),
    }
    (ROOT / "FULL_CODE" / "footprint_details.json").write_text(json.dumps(details, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(details, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
