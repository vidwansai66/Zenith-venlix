# Prompt 6 — Model Footprint Audit & Offline Rules Bundle Report

**Project:** Swasthya Saathi (H5)  
**Measurement Date:** 2026-12-16  
**Benchmark Input:** All `200` test questions in `data/questions_test.csv` via `FULL_CODE/scripts/footprint.py`

---

## 1. Model Disk Footprint vs Prebuilt Index & Runtime Dependencies

### Model Binaries & Tokenizer (Excluded from Git & Final Submission ZIP)
| Artifact | File Path | Actual Size | Role |
| --- | --- | --- | --- |
| Generator (GGUF) | `models/Qwen__Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf` | `468.64 MiB` (`491,401,568 bytes`) | Offline CPU LLM phrasing (`llama-cpp-python 0.3.19`) |
| Embeddings (ONNX) | `models/e5_onnx/model.onnx` | `448.43 MiB` (`470,213,907 bytes`) | Float32 multilingual E5-small (`onnxruntime 1.32.0`) |
| Tokenizer | `models/e5_onnx/tokenizer.json` | `16.29 MiB` (`17,085,157 bytes`) | XLM-R BPE tokenizer (`tokenizers 0.22.2`) |
| **Total Model Disk Footprint** | — | **`933.4 MiB`** (`933.36 MiB`) | Matches `H5_footprint.json` |

### Derived Prebuilt Protocol Index (`FULL_CODE/index/`)
- `FULL_CODE/index/faiss.index` + `FULL_CODE/index/sections.json`: **`0.29 MiB`** total (`107` protocol sections).

### Python Runtime Dependencies (`FULL_CODE/requirements.txt`)
- Backend & API: `pandas 3.1.2`, `numpy 2.5.5`, `fastapi 0.168.1`, `uvicorn 0.57.0`, `pydantic 2.14.4`
- Offline AI Runtime (CPU-only): `onnxruntime 1.32.0`, `tokenizers 0.22.2`, `faiss-cpu 1.16.1`, `rank-bm25 0.2.2`, `rapidfuzz 3.14.7`, `psutil 7.2.2`, `llama-cpp-python 0.3.19` (CPU wheel)
- Verified runtime isolation: **`torch` and `transformers` are never imported** (`torch_imported: false`, `transformers_imported: false`).

---

## 2. Measured Runtime Memory & CPU Latency (`200` Test Questions)

- **Environment:** `Intel64 Family 6 Model 170 Stepping 4, GenuineIntel` (`18` logical CPUs), `Windows-11-10.0.26300-SP0`, `Python 3.13.14`.
- **Memory method:** Windows peak working set (`psutil.Process().memory_info().peak_wset / 2**20`), separating OS/process peak RAM from `933.4 MiB` model disk size.

| Run Profile | `H5_LLM_THREADS` | `H5_EMB_THREADS` | `model_size_mb` | `peak_ram_mb` | `median_latency_ms_cpu` | `p95_latency_ms_cpu` | `mean_latency_ms_cpu` | `load_time_ms` | `offline` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phone-like | `2` | `1` | `933.4` | `1409.8` | `2343.01` | `4352.49` | `1938.54` | `3426.2` | `True` |
| **Default** *(final)* | `4` | `2` | `933.4` | `1527.4` | `2184.55` | `4137.84` | `1784.71` | `3526.4` | `True` |

Deliverables written by `python -m scripts.footprint`:
- [submission/H5_footprint.json](file:///C:/Users/AKHIL/Desktop/Zenith/submission/H5_footprint.json)
- [FULL_CODE/footprint_details.json](file:///C:/Users/AKHIL/Desktop/Zenith/FULL_CODE/footprint_details.json)

---

## 3. Offline Rules Bundle Verification (`FULL_CODE/scripts/export_rules.py`)
- Running `python -m scripts.export_rules` without `--draft` **enforces the human approval guard** and exits cleanly (`SystemExit`) while `APPROVED_BY` / `APPROVED_ON` remain blank (`""`).
- Running `python -m scripts.export_rules --draft` writes [FULL_CODE/rules_bundle.json](file:///C:/Users/AKHIL/Desktop/Zenith/FULL_CODE/rules_bundle.json) with `"approval_status": "UNAPPROVED_DRAFT"` and blank `approved_by: ""`, `approved_on: ""`.
- Verified bundle contents:
  - **Emergency rules:** All `62` rules from `ai/danger_rules.py`, explicit urgencies (`IMMEDIATE_108`, `SAME_DAY_MO`), `12` protocol thresholds, negations, clause breaks, contexts, exact quotes, and leaf IDs (`all_rule_ids_in_index: true`).
  - **Scope & refusal rules:** All `7` OOS topic groups, `SCP-1.2` / `SCP-1.3` / `ESC-1.1` source mappings, `23` `IN_PROTOCOL_ITEMS`, regex patterns, and redirect templates (`all_scope_ids_in_index: true`).
  - **Glossary:** All `58` bilingual Hinglish/Hindi entries from `ai/glossary.py`.
  - **Offline load:** Confirmed `offline: true` and verified by `tests/test_prompt6_bundle.py`.

---

## 4. Optional Quantization Script (`FULL_CODE/scripts/quantize_e5.py`)
- Created verbatim per `BUILD_PROMPTS.md` Prompt 6 specification.
- **Not executed** and `model.onnx` was not modified or replaced (requires explicit human approval and `onnx` review).

---

## 5. Remaining Deployment Limitations
1. **Unquantized E5 float32 (`448.43 MiB`):** Total disk footprint is `933.4 MiB` (`peak_ram_mb = 1527.4` default / `1409.8` phone-like). Dynamic int8 quantization (`scripts/quantize_e5.py`) remains available upon human approval.
2. **Blank Human Approval Signatures:** `APPROVED_BY` and `APPROVED_ON` remain intentionally empty (`""`) in `ai/danger_rules.py`, `ai/scope.py`, and `rules_bundle.json` until human clinical sign-off.
3. **Final Test Submission Scope:** Prompt 6 covers footprint and rules export only; generating `submission/H5_answers.jsonl` runs in Prompt 7 after approval.
