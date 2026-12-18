# GitHub Sync Audit Report (`Zenith-venlix`)

- **Local Workspace:** `C:\Users\AKHIL\Desktop\Zenith` (not initialized as a `.git` working tree)
- **Target Remote Repository:** `https://github.com/vidwansai66/Zenith-venlix` (cloned separately to temporary integration folder for branch `akhil-ai-rag-module`)
- **Remote `origin/main` HEAD:** `15f02fe` (`Integrate frontend with backend data API, ASHA register auth, and custom logo`)

---

## 1. Already Present and Identical (CRLF/LF-Equivalent)
These files match remote `origin/main` in content (only Windows CRLF vs Unix LF line endings differ locally):
- `baseline/baseline.py`
- `download_models.py`
- `evaluate.py`
- `MODELS.md`
- `sample_submission/H5_answers.jsonl`
- `sample_submission/H5_footprint.json`
- `sample_submission/H5_visit_list.csv`

*(Leave untouched on remote.)*

---

## 2. New AI Files Missing from GitHub (Safe Additions)

### Core AI/RAG & Safety Engine (`FULL_CODE/ai/`)
- `FULL_CODE/ai/__init__.py`
- `FULL_CODE/ai/kb.py` (Prompt 1: parses 9 protocol markdown documents into leaf sections)
- `FULL_CODE/ai/normalize.py` (Prompt 1 + 4.1: text folding, tokenization, shared `STOPWORDS`, `bm_tokens`)
- `FULL_CODE/ai/glossary.py` (Prompt 1 + 4 + 4.1: word-boundary Hinglish/Hindi-to-protocol glossary)
- `FULL_CODE/ai/embedder.py` (Prompt 1: offline E5 ONNX Runtime embedder supporting `tokenizers` 0.x/1.x)
- `FULL_CODE/ai/build_index.py` (Prompt 1: offline FAISS + metadata index builder)
- `FULL_CODE/ai/danger_rules.py` (Prompt 2A/2B/B1–B3: human-reviewable danger rule table; `APPROVED_BY`/`APPROVED_ON` left blank for human sign-off)
- `FULL_CODE/ai/danger.py` (Prompt 2B/B1–B3: deterministic pre-LLM emergency & urgency engine)
- `FULL_CODE/ai/scope.py` (Prompt 3B: deterministic scope, refusal, and clarification classifier)
- `FULL_CODE/ai/retrieve.py` (Prompt 4 + 4.1: offline hybrid BM25 + E5/FAISS retriever)
- `FULL_CODE/ai/answer.py` (Prompt 4 + 4.1: local CPU Qwen GGUF grounded answerer & extractive fallback)
- `FULL_CODE/ai/pipeline.py` (Prompt 4: 6-gate offline RAG safety pipeline)

### Prebuilt Section Index (`FULL_CODE/index/`)
- `FULL_CODE/index/faiss.index` (~164 KB, 384-dim E5 protocol section vectors)
- `FULL_CODE/index/sections.json` (~137 KB, parsed protocol leaf metadata)

*(Small derived artifacts only; zero model weights, zero synthetic CSV/patient/truth data.)*

### AI Validation & CLI Scripts (`FULL_CODE/scripts/`)
No filename collisions with Vidwan's scripts (`audit_cleaning.py`, `generate_visit_list.py`, `parse_vis_rules.py`, `profile_data.py`, `run_phase4_engine.py`, `validate_phase5.py`):
- `FULL_CODE/scripts/ask.py`
- `FULL_CODE/scripts/check_env.py`
- `FULL_CODE/scripts/danger_dev_check.py`
- `FULL_CODE/scripts/dev_view.py`
- `FULL_CODE/scripts/eval_pipeline_dev.py`
- `FULL_CODE/scripts/gate_patch_baseline.py`
- `FULL_CODE/scripts/parse_check.py`

### AI Tests (`FULL_CODE/tests/`)
No filename collisions with Vidwan's tests (`test_phase1_loader.py` through `test_phase6_api_and_submission.py`):
- `FULL_CODE/tests/test_answer.py`
- `FULL_CODE/tests/test_danger.py`
- `FULL_CODE/tests/test_dev_gate.py`
- `FULL_CODE/tests/test_pipeline.py`
- `FULL_CODE/tests/test_retrieve.py`
- `FULL_CODE/tests/test_rule_sources.py`
- `FULL_CODE/tests/test_scope.py`
- `FULL_CODE/tests/test_scope_sources.py`

### AI Technical Reviews, Audit Notes & Setup (`FULL_CODE/notes/`, root of `FULL_CODE/`)
- `FULL_CODE/notes/esc_sign_table.md` (Prompt 2A danger-sign review table)
- `FULL_CODE/notes/scope_review.md` (Prompt 3A scope & refusal review)
- `FULL_CODE/notes/results_log.md` (Prompt 2C/3B/4/4.1 measured checkpoint log)
- `FULL_CODE/notes/github_sync_audit.md` (this report)
- `FULL_CODE/env.ps1` (Windows UTF-8 & offline environment helper)
- `FULL_CODE/AGENT_RULES.md` (AI safety & coding workflow guardrails)
- `FULL_CODE/BUILD_PROMPTS.md` (Prompt 0–5 specification)

---

## 3. Existing Files Requiring Careful Merging / Preservation
1. **`FULL_CODE/config.py`** (`REAL_DIFF`)
   - Remote defines Vidwan's backend constants: `ROOT`, `FULL_CODE_DIR`, `DATA_DIR`, `PROTOCOLS_DIR`, `SUBMISSION_DIR`, `SUBMISSION_DEV_DIR`, `TODAY = date(2026, 10, 26)`, `TODAY_ISO = "2026-10-26"`, `VIS_PROTOCOL_PATH`, `EVALUATE_PATH`.
   - Local defines Akhil's AI constants: UTF-8 stream reconfiguration, `DATA`, `MODELS`, `INDEX`, `LLM_PATH`, `EMB_DIR`, `EMB_ONNX_FILE`, `TOKENIZER_FILE`, `LLM_THREADS`, `EMB_THREADS`, `REFERRAL_FACILITY`, `MAX_CITATIONS`, `MAX_ANSWER_CHARS`, `TODAY = "2026-10-26"`.
   - **Resolution:** Verified zero files in `FULL_CODE/ai/`, `scripts/`, or `tests/` read `config.TODAY`. Preserve `TODAY = date(2026, 10, 26)` and all Vidwan constants verbatim, and merge all Akhil AI constants additively.
2. **`FULL_CODE/requirements.txt`** (exists on remote only)
   - Remote pins Vidwan's backend deps (`pandas`, `numpy`, `fastapi`, `uvicorn`, `pydantic`, `httpx`, `pytest`, `matplotlib`).
   - **Resolution:** Preserve all existing lines unchanged and append required AI dependencies (`onnxruntime`, `tokenizers`, `faiss-cpu`, `rank-bm25`, `rapidfuzz`, `psutil`, `llama-cpp-python`). Do not include `torch` or `transformers`.
3. **`FULL_CODE/scripts/__init__.py`** (`REAL_DIFF`)
   - Remote contains `"""CLI scripts for running and validating the H5 data pipeline."""`; local is empty.
   - **Resolution:** Keep remote version unchanged.
4. **`README.md`** (`REAL_DIFF`)
   - Remote contains Vidwan & Rajeev's live repository `README.md` (original problem-pack README is already preserved on remote as `PACK_README.md`).
   - **Resolution:** Preserve remote `README.md` without overwriting team documentation.

---

## 4. Local-Only Files Excluded (Must NEVER Be Committed)
- `.venv/` (local Python virtual environment)
- `models/` (`qwen2.5-0.5b-instruct-q4_k_m.gguf`, `model.onnx`, `tokenizer.json`, etc.)
- `data/` (`protocols/`, `questions_dev.csv`, `questions_test.csv`, `dev_truth.jsonl`, register CSVs — git-ignored via `/data/`)
- `submission_dev/`, `submission_dev_gate/`, `submission_dev_rag/` (intermediate dev outputs/reports)
- `__pycache__/`, `.pytest_cache/`

---

## 5. Team Coexistence & Conflict Assessment
- **Vidwan's work preserved untouched:** `FULL_CODE/data_engine/`, `FULL_CODE/api/`, `docs/`, `submission/H5_visit_list.csv`, `FULL_CODE/scripts/{audit_cleaning,generate_visit_list,parse_vis_rules,profile_data,run_phase4_engine,validate_phase5}.py`, `FULL_CODE/tests/test_phase*.py`.
- **Rajeev's work preserved untouched:** `FULL_CODE/frontend/`, `FRONTEND_INTEGRATION_HANDOFF.md`.
- **Zero symbol/module collisions detected** once `FULL_CODE/config.py` and `FULL_CODE/requirements.txt` are cleanly merged.
