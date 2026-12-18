"""Shared configuration and fixed constants for the H5 Backend, Data Engineering, and AI/RAG modules."""

import os
import sys
from datetime import date
from pathlib import Path

# Keep Devanagari and multilingual outputs safe on Windows consoles.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parents[1]
FULL_CODE_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
PROTOCOLS_DIR = DATA_DIR / "protocols"
SUBMISSION_DIR = ROOT / "submission"
SUBMISSION_DEV_DIR = ROOT / "submission_dev"

# Fixed reference date mandated by the problem statement and VIS-1.1.
# Never replace with date.today().
TODAY = date(2026, 10, 26)
TODAY_ISO = "2026-10-26"

VIS_PROTOCOL_PATH = PROTOCOLS_DIR / "09_VIS_daily_visit_list_rules.md"
PACK_DIR = FULL_CODE_DIR / "pack"
EVALUATE_PATH = PACK_DIR / "evaluate.py"
SAMPLE_SUBMISSION_DIR = PACK_DIR / "sample_submission"

# --- AI / Offline RAG Module Settings ---
DATA = DATA_DIR
MODELS = ROOT / "models"
INDEX = FULL_CODE_DIR / "index"  # rebuilt by: python -m ai.build_index

LLM_PATH = MODELS / "Qwen__Qwen2.5-0.5B-Instruct-GGUF" / "qwen2.5-0.5b-instruct-q4_k_m.gguf"
EMB_DIR = MODELS / "e5_onnx"
_DEFAULT_EMB_ONNX = "model_int8.onnx" if (EMB_DIR / "model_int8.onnx").exists() else "model.onnx"
EMB_ONNX_FILE = os.getenv("H5_EMB_ONNX", _DEFAULT_EMB_ONNX)
TOKENIZER_FILE = EMB_DIR / "tokenizer.json"

LLM_THREADS = int(os.getenv("H5_LLM_THREADS", "4"))
EMB_THREADS = int(os.getenv("H5_EMB_THREADS", "2"))

REFERRAL_FACILITY = "Chandrapuri District Hospital"
MAX_CITATIONS = 2
MAX_ANSWER_CHARS = 400
