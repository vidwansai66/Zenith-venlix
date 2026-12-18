"""Export offline AI runtime assets (models, rules bundle, sections, FAISS float32 vectors,
and compact binary E5 Unigram vocab) into Android app assets (`assets/ai/`).

Large binary assets (`assets/ai/`) are gitignored so private/large model weights are
never committed to Git.

Usage (from repo root or FULL_CODE/):
    python -m scripts.prepare_android_ai_assets
    python -m scripts.prepare_android_ai_assets --skip-models
"""

from __future__ import annotations

import argparse
import json
import shutil
import struct
import sys
from pathlib import Path

import faiss
import numpy as np

FULL_CODE_DIR = Path(__file__).resolve().parents[1]
if str(FULL_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(FULL_CODE_DIR))

from ai import scope  # noqa: E402
from ai.answer import INSUFFICIENT_FALLBACK  # noqa: E402
from ai.normalize import STOPWORDS  # noqa: E402
from ai.pipeline import DEFAULT_COS_FLOOR  # noqa: E402
from api import multilingual  # noqa: E402
from config import (  # noqa: E402  # Allow sys.path setup for FULL_CODE modules before project imports.
    EMB_DIR,
    EMB_ONNX_FILE,
    INDEX,
    LLM_PATH,
    MAX_ANSWER_CHARS,
    MAX_CITATIONS,
    REFERRAL_FACILITY,
    TOKENIZER_FILE,
)  # noqa: E402
from scripts.export_rules import build_bundle  # noqa: E402

ANDROID_AI_ASSETS_DIR = FULL_CODE_DIR / "frontend" / "android" / "app" / "src" / "main" / "assets" / "ai"


def export_e5_vocab_bin(tokenizer_json_path: Path, out_path: Path) -> int:
    data = json.loads(tokenizer_json_path.read_text(encoding="utf-8"))
    model = data["model"]
    vocab = model["vocab"]
    unk_id = int(model.get("unk_id", 3))

    added = {a["content"]: int(a["id"]) for a in data.get("added_tokens", [])}
    bos_id = added.get("<s>", 0)
    pad_id = added.get("<pad>", 1)
    eos_id = added.get("</s>", 2)

    with out_path.open("wb") as f:
        f.write(struct.pack("<4sIIIIII", b"E5VB", 1, bos_id, pad_id, eos_id, unk_id, len(vocab)))
        for piece, score in vocab:
            raw = piece.encode("utf-8")
            f.write(struct.pack("<Hf", len(raw), float(score)))
            f.write(raw)
    return len(vocab)


def export_faiss_vectors_bin(faiss_index_path: Path, out_path: Path) -> tuple[int, int]:
    idx = faiss.read_index(str(faiss_index_path))
    ntotal = int(idx.ntotal)
    dim = int(idx.d)
    vecs = np.asarray(idx.reconstruct_n(0, ntotal), dtype="<f4")
    if vecs.shape != (ntotal, dim):
        raise ValueError(f"Unexpected FAISS matrix shape {vecs.shape}, expected ({ntotal}, {dim})")
    with out_path.open("wb") as f:
        f.write(struct.pack("<4sII", b"FAIP", ntotal, dim))
        f.write(vecs.tobytes())
    return ntotal, dim


def export_ai_rules_bundle(out_path: Path) -> None:
    bundle = build_bundle()
    bundle["config"] = {
        "cos_floor": DEFAULT_COS_FLOOR,
        "top_k": 3,
        "max_citations": MAX_CITATIONS,
        "max_answer_chars": MAX_ANSWER_CHARS,
        "referral_facility": REFERRAL_FACILITY,
        "insufficient_fallback": INSUFFICIENT_FALLBACK,
    }
    bundle["stopwords"] = sorted(STOPWORDS)
    bundle["scope_extra"] = {
        "always_oos_drugs": scope._ALWAYS_OOS_DRUGS.pattern,
        "insulin": scope._INSULIN.pattern,
        "dose_intent": scope._DOSE_INTENT.pattern,
        "drug_words": scope._DRUG_WORDS.pattern,
        "amount_or_change": scope._AMOUNT_OR_CHANGE.pattern,
        "sex_determination": scope._SEX_DET.pattern,
        "diagnostic_oos": scope._DIAGNOSTIC_OOS.pattern,
        "urine_report": scope._URINE_REPORT.pattern,
        "urine_in_scope": scope._URINE_IN_SCOPE.pattern,
        "hiv_tb": scope._HIV_TB.pattern,
        "malaria": scope._MALARIA.pattern,
        "tracking_ctx": scope._TRACKING_CTX.pattern,
        "malaria_test_ctx": scope._MALARIA_TEST_CTX.pattern,
        "tx_or_dx_ask": scope._TX_OR_DX_ASK.pattern,
        "other_disease": scope._OTHER_DISEASE.pattern,
        "repro_explicit": scope._REPRO_EXPLICIT.pattern,
        "fp_phrase": scope._FP_PHRASE.pattern,
        "fp_counsel_ctx": scope._FP_COUNSEL_CTX.pattern,
        "fp_prescribe_ask": scope._FP_PRESCRIBE_ASK.pattern,
        "admin_oos": scope._ADMIN_OOS.pattern,
        "unrelated_oos": scope._UNRELATED_OOS.pattern,
        "child_age_given": scope._CHILD_AGE_GIVEN.pattern,
        "trimester_given": scope._TRIMESTER_GIVEN.pattern,
        "hb_value": scope._HB_VALUE.pattern,
        "bp_value": scope._BP_VALUE.pattern,
    }
    bundle["multilingual"] = {
        "tenglish_words_re": multilingual._TENGLISH_WORDS_RE.pattern,
        "hinglish_words_re": multilingual._HINGLISH_WORDS_RE.pattern,
        "telugu_concept_map": [list(pair) for pair in multilingual._TELUGU_CONCEPT_MAP],
        "lang_labels": multilingual._LANG_LABELS,
        "section_summaries": multilingual._SECTION_SUMMARIES,
        "doc_topic_prefix": multilingual._DOC_TOPIC_PREFIX,
    }
    out_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")


def copy_if_changed(src: Path, dst: Path) -> None:
    if not src.exists():
        raise FileNotFoundError(f"Required model/index file missing: {src}")
    if dst.exists() and dst.stat().st_size == src.stat().st_size:
        print(f"up-to-date: {dst.name} ({dst.stat().st_size / (1024 * 1024):.2f} MiB)")
        return
    shutil.copy2(src, dst)
    print(f"copied    : {dst.name} ({dst.stat().st_size / (1024 * 1024):.2f} MiB)")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-models", action="store_true", help="Skip copying large ONNX/GGUF files")
    args = parser.parse_args()

    ANDROID_AI_ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    sec_src = INDEX / "sections.json"
    faiss_src = INDEX / "faiss.index"
    if not sec_src.exists() or not faiss_src.exists():
        raise FileNotFoundError(f"Missing AI index files in {INDEX}")

    copy_if_changed(sec_src, ANDROID_AI_ASSETS_DIR / "sections.json")
    n_secs, dim = export_faiss_vectors_bin(faiss_src, ANDROID_AI_ASSETS_DIR / "faiss_vectors.bin")
    print(f"exported  : faiss_vectors.bin ({n_secs} x {dim})")

    vocab_count = export_e5_vocab_bin(TOKENIZER_FILE, ANDROID_AI_ASSETS_DIR / "e5_vocab.bin")
    print(f"exported  : e5_vocab.bin ({vocab_count} pieces)")

    export_ai_rules_bundle(ANDROID_AI_ASSETS_DIR / "ai_rules_bundle.json")
    print("exported  : ai_rules_bundle.json")

    if not args.skip_models:
        copy_if_changed(EMB_DIR / EMB_ONNX_FILE, ANDROID_AI_ASSETS_DIR / "model.onnx")
        copy_if_changed(LLM_PATH, ANDROID_AI_ASSETS_DIR / LLM_PATH.name)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
