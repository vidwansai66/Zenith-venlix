# SWASTHYA SAATHI

## Contents
- [Quick start (5 minutes)](#quick-start-5-minutes)
- [1. Project Overview](#1-project-overview)
- [2. Problem Statement and Objectives](#2-problem-statement-and-objectives)
- [3. System Architecture](#3-system-architecture)
- [4. Team Contributions and Ownership](#4-team-contributions-and-ownership)
- [5. AI Intelligence and RAG Architecture](#5-ai-intelligence-and-rag-architecture)
- [6. Emergency Detection and Safety Design](#6-emergency-detection-and-safety-design)
- [7. Protocol Retrieval, Citations and Refusal Logic](#7-protocol-retrieval-citations-and-refusal-logic)
- [8. Backend and Data Engine](#8-backend-and-data-engine)
- [9. Frontend and API Integration](#9-frontend-and-api-integration)
- [10. Technology Stack](#10-technology-stack)
- [11. Windows Installation and Setup](#11-windows-installation-and-setup)
- [12. Model and Data Requirements](#12-model-and-data-requirements)
- [13. Running the Complete Application](#13-running-the-complete-application)
- [14. Rebuilding the RAG Index](#14-rebuilding-the-rag-index)
- [15. Running Tests and Development Evaluation](#15-running-tests-and-development-evaluation)
- [16. Generating and Validating Submission Files](#16-generating-and-validating-submission-files)
- [17. Evaluation Results](#17-evaluation-results)
- [18. Hardware Footprint and Offline Performance](#18-hardware-footprint-and-offline-performance)
- [19. Limitations, Privacy & Known Issues](#19-limitations-privacy--known-issues)
- [20. Future Improvements](#20-future-improvements)
- [21. Android APK Build & Reproducibility (`FULL_CODE/frontend/android/`)](#21-android-apk-build--reproducibility-full_codefrontendandroid)
- [22. MedShield V2 Field Operations & Release Readiness](#22-medshield-v2-field-operations--release-readiness)
- [23. AI Usage, Pre-Built Code, Licences & Originality Declaration (Rule 12)](#23-ai-usage-pre-built-code-licences--originality-declaration-rule-12)
- [How this repository follows the Participant Coding Guidelines](#how-this-repository-follows-the-participant-coding-guidelines)
- [Field features added after submission (19 Dec)](#field-features-added-after-submission-19-dec)

## Quick start (5 minutes)

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r FULL_CODE\requirements.txt
# Place synthetic dataset & protocols/ into .\data\ (skipped tests still allow offline fresh-clone pytest)
python FULL_CODE\pack\download_models.py --dir models
Set-Location FULL_CODE
python -m pytest -q
python -m scripts.ask "3rd ANC kab hota hai?"
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
# In a second terminal from FULL_CODE\:
python -m uvicorn api.data_app:app --host 127.0.0.1 --port 8001
```

**macOS / Linux (bash):**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r FULL_CODE/requirements.txt
# Place synthetic dataset & protocols/ into ./data/ (skipped tests still allow offline fresh-clone pytest)
python FULL_CODE/pack/download_models.py --dir models
cd FULL_CODE
python -m pytest -q
python -m scripts.ask "3rd ANC kab hota hai?"
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000 &
python -m uvicorn api.data_app:app --host 127.0.0.1 --port 8001
```

---

## 1. Project Overview

**Swasthya Saathi** (ZENITH '26 · HC-05) is an offline, CPU-only clinical-protocol assistant and daily household visit-planning platform built for **ASHA** (Accredited Social Health Activist) and **ANM** (Auxiliary Nurse Midwife) frontline health workers in the synthetic **Chandrapuri Block** setting.

The system combines three integrated modules:
- **Deterministic Safety & Offline RAG AI Engine (`FULL_CODE/ai/`, `FULL_CODE/api/main.py`):** Evaluates health-worker queries in Hinglish, Roman Hindi, English, and Devanagari with hard-coded emergency detection running before any model inference, strict scope/refusal rules, hybrid BM25 + E5 ONNX / FAISS protocol retrieval, local Qwen GGUF phrasing, and leaf section citations (`MAX_CITATIONS = 2`).
- **Backend & Data Engineering (`FULL_CODE/data_engine/`, `FULL_CODE/api/data_app.py`, `FULL_CODE/api/visit_routes.py`, `FULL_CODE/api/sync_store.py`):** Converts the synthetic Chandrapuri Block household register into the prioritized daily ASHA visit list (`2026-10-26` evaluator baseline, device local date in production APK), serves `/v1/data/*`, and processes authenticated idempotent offline sync batches (`/v1/data/sync/*`).
- **ASHA Worker Web & Android Mobile App (`FULL_CODE/frontend/`):** React 19 + TypeScript + Vite 8 + Capacitor Android application (**MedShield**) featuring offline SQLite storage, PBKDF2 local ASHA authentication, native `SwasthyaAi` on-device inference (llama.cpp `Qwen2.5-0.5B` GGUF + ONNX Runtime `multilingual-e5-small`), offline Telugu voice input (Vosk `vosk-model-small-te-0.42`), multilingual protocol responses across all 107 leaf sections (English, Hinglish, Hindi, Tenglish, Telugu), and an offline-first sync queue.

Original hackathon problem pack instructions are preserved in [PACK_README.md](FULL_CODE/pack/PACK_README.md).

---

## 2. Problem Statement and Objectives

Frontline health workers operate on low-end devices with intermittent or zero connectivity across rural households and must make rapid maternal, newborn, child-health, nutrition, immunisation, and chronic-disease follow-up decisions without carrying physical protocol books.

Core project objectives:
1. Answer protocol questions **only from the nine provided protocol documents**, citing at most 2 leaf section IDs (`### <DOC>-<X.Y>`).
2. Execute **completely offline on CPU** without paid APIs, cloud calls, or runtime `torch` / `transformers` dependencies, with measured model disk size, peak RAM, and CPU latency.
3. Run a **deterministic danger-sign escalation layer before any LLM runs**, distinguishing `IMMEDIATE_108` referrals (to Chandrapuri District Hospital via 108/102) from `SAME_DAY_MO` Medical Officer referrals.
4. Refuse out-of-scope clinical diagnosis, unsupported medication dosing, administrative queries, and insufficient-evidence questions by redirecting to the Medical Officer / ANM.
5. Produce a deterministic, prioritized daily visit list (`submission/H5_visit_list.csv`) covering the entire 500-household synthetic register on `2026-10-26`.

---

## 3. System Architecture

```text
+-------------------------------------------------------------------------+
|               Frontend UI (FULL_CODE/frontend/, 127.0.0.1:3000)         |
|          React 19 + TypeScript + Vite 8 (ASHA Worker Workspace)         |
+--------------------+----------------------------------+-----------------+
                     | HTTP (localhost CORS)            | HTTP (localhost CORS)
                     v                                  v
+--------------------+------------------+  +------------+-----------------+
| AI Service (api/main.py, :8000)       |  | Data Service (api/data_app.py,|
| - GET  /v1/health                     |  | 127.0.0.1:8001)              |
| - POST /v1/ask                        |  | - GET /v1/data/health        |
| - GET  /v1/sections/{sid}             |  | - GET /v1/data/ashas         |
+--------------------+------------------+  | - GET /v1/data/visit-list    |
                     |                     | - GET /v1/data/households... |
                     v                     | - GET /v1/data/members/{id}  |
+--------------------+------------------+  +------------+-----------------+
| 6-Gate AI Pipeline (ai/pipeline.py)   |               |
|  1. Danger Rules (ai/danger.py)       |               v
|  2. Scope/Refusal (ai/scope.py)       |  +------------+-----------------+
|  3. Hybrid Search (ai/retrieve.py)    |  | Data Engine (data_engine/)   |
|  4. Evidence Floor (cos >= 0.80, BM25)|  | loader -> cleaner -> mapping |
|  5. Qwen GGUF Phrasing (ai/answer.py) |  | -> vis_parser -> rules       |
|  6. Groundedness & Citation Check     |  | -> visit_list / service      |
+---------------------------------------+  +------------------------------+
```

Repository layout (strict submission top-level holds only `.gitignore`, `README.md`, `submission/`, and `FULL_CODE/`):

```text
Zenith-Venlix/
├── .gitignore                        # Ignores data/, models/, .venv/, *.onnx, *.gguf, submission_dev/, etc.
├── README.md                         # Project documentation (this file)
├── data/                             # Local-only synthetic pack CSVs & protocols (git-ignored)
├── models/                           # Local-only downloaded GGUF & ONNX models (git-ignored)
├── submission/
│   ├── H5_answers.jsonl              # 200 validated test answers (AI module)
│   ├── H5_visit_list.csv             # 346 prioritized due rows (Data module)
│   └── H5_footprint.json             # Measured offline CPU/RAM/disk footprint
└── FULL_CODE/
    ├── .env.example                  # Sample environment variables (empty/dummy defaults only)
    ├── requirements.txt              # Combined Data Engine + Offline AI dependencies
    ├── config.py                     # Fixed TODAY = 2026-10-26 & canonical paths
    ├── env.ps1                       # Offline HF/UTF-8 environment flags for PowerShell
    ├── rules_bundle.json             # Offline exported rules draft (UNAPPROVED_DRAFT)
    ├── footprint_details.json        # Detailed CPU/memory/latency benchmark report
    ├── ai/                           # Offline RAG, deterministic safety & rules modules
    ├── data_engine/                  # Deterministic VIS data cleaning & visit-list engine
    ├── api/                          # FastAPI AI service (main.py) & Data service (data_app.py)
    ├── frontend/                     # React 19 + TypeScript + Vite 8 + Capacitor Android app
    ├── gateway/                      # Optional offline GSM emergency gateway module
    ├── index/                        # Prebuilt FAISS + sections metadata (107 leaf sections)
    ├── notebooks/                    # 01_eda_and_vis_profiling.ipynb (EDA & VIS profiling)
    ├── pack/                         # Preserved hackathon starter pack (evaluate.py, baseline/, sample_submission/, download_models.py, PACK_README.md)
    ├── docs/                         # Core architecture, API, data, handoff & model docs ([index](FULL_CODE/docs/README.md))
    │   ├── ai_usage/                 # Prompt specs & agent rules (BUILD_PROMPTS.md, AGENT_RULES.md)
    │   └── reports/                  # Phase audits, benchmarks & release verification reports
    ├── notes/                        # Source-traceable rule tables, dev logs & sync audits
    ├── scripts/                      # CLI utilities for checks, eval, API export & submission
    └── tests/                        # Unit, source-quote, gate, API, layout & visit-list tests
```

---

## 4. Team Contributions and Ownership

| Team Member | Owned Areas | Scope & Deliverables |
| --- | --- | --- |
| **Vidwan** | Backend & Data Engineering | `FULL_CODE/data_engine/*`, `FULL_CODE/api/visit_routes.py`, `FULL_CODE/api/data_app.py`, `FULL_CODE/scripts/generate_visit_list.py`, `FULL_CODE/scripts/validate_phase5.py`, `FULL_CODE/docs/*`, and `submission/H5_visit_list.csv` (`346` data rows; isolated `visit_list_score = 1.0000`). |
| **Akhil** | AI / ML, RAG & Safety | `FULL_CODE/ai/*`, `FULL_CODE/api/main.py`, `FULL_CODE/api/openapi.json`, AI scripts/tests, `FULL_CODE/index/*`, `FULL_CODE/rules_bundle.json`, `FULL_CODE/footprint_details.json`, `submission/H5_answers.jsonl`, and `submission/H5_footprint.json`. |
| **Rajeev** | Frontend | `FULL_CODE/frontend/*` and [FRONTEND_INTEGRATION_HANDOFF.md](FULL_CODE/docs/FRONTEND_INTEGRATION_HANDOFF.md) — React/TypeScript ASHA worker dashboard, AI chat UI, escalation alert & refusal cards, and HTTP service adapters. |

---

## 5. AI Intelligence and RAG Architecture

The AI pipeline in `FULL_CODE/ai/pipeline.py` (`Assistant`) enforces a strict 6-gate execution order:

1. **Gate 1 — Deterministic Emergency Detection (`ai/danger.py`, `ai/danger_rules.py`):** Evaluates the pre-folded clause-split query against `64` protocol-grounded rules and numeric thresholds before scope checking, retrieval, or LLM calls.
2. **Gate 2 — Deterministic Scope & Refusal (`ai/scope.py`):** Classifies non-emergency questions into `OUT_OF_SCOPE`, `INSUFFICIENT_INFORMATION`, `CLARIFICATION_REQUIRED`, or `IN_SCOPE` using `7` OOS topic categories, `23` `IN_PROTOCOL_ITEMS`, and explicit dose/diagnostic/unrelated-disease guards.
3. **Gate 3 — Hybrid Retrieval (`ai/retrieve.py`):** Only `IN_SCOPE` queries reach retrieval. Combines normalized token **BM25** (`rank_bm25.BM25Okapi`) enhanced by `58` bilingual Hinglish/Hindi glossary expansions (`ai/glossary.py`) with **384-dimensional dense vector search** (`faiss.IndexFlatIP` using `E5Onnx` in `ai/embedder.py`) fused via **Reciprocal Rank Fusion (RRF)** over the `107` protocol leaf sections (`ai/kb.py`).
4. **Gate 4 — Retrieval Confidence & Lexical Evidence Floor (`Assistant._validate_evidence`):** Requires at least one retrieval hit, `max(similarity) >= DEFAULT_COS_FLOOR` (`0.80`) among the top 2 hits, and `bm25_score > 0`; otherwise fails closed to `INSUFFICIENT_INFORMATION` (`SCP-1.3`, `SCP-1.2`).
5. **Gate 5 — Grounded Answer Generation (`ai/answer.py`):** Formats concise protocol-extractive facts with a constrained CPU `Qwen2.5-0.5B-Instruct` GGUF phrasing pass (`temperature = 0`, `max_tokens = 96`, serialized under a thread lock). Works with `--no-llm` / `USE_LLM=0` in extractive fallback mode.
6. **Gate 6 — Output Grounding & Citation Validation (`Assistant._validate_output`):** Verifies non-empty output, `1`–`2` leaf citations matching retrieved hits, and rejects hallucinated section IDs or ungrounded answers back to `INSUFFICIENT_FALLBACK`.

---

## 6. Emergency Detection and Safety Design

**The LLM never decides whether an emergency exists or whether to refuse.**

- **Deterministic pre-LLM execution:** `ai/danger.check(question)` runs first on every query using Hinglish/Hindi normalization (`ai/normalize.py`), decimal-safe clause splitting, and context/negation rules (`ESC` rules require explicit clinical qualifiers—for example, `ESC-5.3` two-of-four severe dehydration logic, `ESC-5.5` MUAC `< 11.5 cm` + complication or bilateral pitting oedema, and explicit pregnancy/newborn contexts).
- **Two-tier clinical urgency routing:**
  - **`IMMEDIATE_108`:** Life-threatening or acute ESC danger signs return `"REFER IMMEDIATELY to Chandrapuri District Hospital (call 108/102)"` with the cited `ESC-*` leaf ID(s).
  - **`SAME_DAY_MO`:** Urgent non-108 triggers—such as pregnancy BP `>= 140/90` without additional pre-eclampsia signs (`ESC-2.3`), asymptomatic severe adult BP `>= 180` systolic or `>= 110` diastolic (`ESC-6.4`), or low blood glucose `< 70 mg/dl` in an awake person able to swallow (`ESC-6.3`)—route to `"Refer to the Medical Officer the SAME DAY"` with precedence `IMMEDIATE_108 > SAME_DAY_MO`.
- **Approval guard & draft status:**
  - `FULL_CODE/ai/danger_rules.py` and `FULL_CODE/ai/scope.py` retain blank `APPROVED_BY = ""` and `APPROVED_ON = ""` fields until an authorized human clinician reviews and signs them.
  - `FULL_CODE/rules_bundle.json` (exported via `scripts/export_rules.py --draft`) is explicitly stamped `"approval_status": "UNAPPROVED_DRAFT"`. Running `scripts.export_rules` without `--draft` or instantiating `Assistant(require_human_approval=True)` enforces human sign-off checks.

---

## 7. Protocol Retrieval, Citations and Refusal Logic

- **Strict leaf citations:** Protocol markdown headers (`### ANC-1.2`, etc.) are parsed into `107` leaf sections by `ai/kb.py`. Every escalation or protocol answer cites `1` to `2` leaf section IDs (`MAX_CITATIONS = 2`), checked against `FULL_CODE/index/sections.json`.
- **Out-of-scope refusals (`OUT_OF_SCOPE`):** Unsupported antibiotic/chronic-medication doses (including insulin dosage queries mentioning blood sugar), unsupported diagnostics (ultrasound, X-ray, Widal), sex determination (`SCP-1.2`), non-protocol diseases, and unrelated general questions set `refused: true`, `escalate: false`, and redirect the worker to the Medical Officer / supervising ANM citing `SCP-1.2` / `SCP-1.3`.
- **Insufficient evidence & clarification:** Ambiguous dosage questions lacking required age/weight context (such as ORS dosing without child age) trigger `CLARIFICATION_REQUIRED`; low-confidence retrieval (`similarity < 0.80` or zero BM25 overlap) fails closed to `INSUFFICIENT_INFORMATION`.

---

## 8. Backend and Data Engine

*(Preserved from Vidwan's Data Engine documentation)*

The offline, deterministic Backend & Data Engineering layer for **Chandrapuri Block** (ZENITH '26 · HC-05) converts the synthetic household register into the prioritized daily ASHA visit list for the fixed reference date **`2026-10-26`** and exposes a FastAPI data service under `/v1/data/*`:

- **`FULL_CODE/config.py`**: Fixed `TODAY = 2026-10-26` & canonical paths.
- **`FULL_CODE/data_engine/loader.py`**: CSV loading & `;` / `CODE:YYYY-MM-DD` parsing.
- **`FULL_CODE/data_engine/cleaner.py`**: Vaccine normalization, earliest-date dedup, BP `'0/0'` cleaning, audit.
- **`FULL_CODE/data_engine/mapping.py`**: Member `<->` household `<->` ASHA `<->` village validation.
- **`FULL_CODE/data_engine/vis_parser.py`**: Machine-readable parser for `09_VIS_daily_visit_list_rules.md`.
- **`FULL_CODE/data_engine/rules.py`**: Complete VIS rule engine, status, high-risk, priority 1–3.
- **`FULL_CODE/data_engine/visit_list.py`**: Pipeline orchestrator, CSV validator, dev-truth comparison.
- **`FULL_CODE/data_engine/service.py`**: Read-only `VisitDataService` query layer.
- **`FULL_CODE/api/visit_routes.py`**: FastAPI `APIRouter` (`/v1/data/*`).
- **`FULL_CODE/api/data_app.py`**: Standalone FastAPI app (`127.0.0.1:8001`).

### Key Data Engine Commands (Run from `FULL_CODE\` in Windows PowerShell)

```powershell
Set-Location FULL_CODE

# 1. Run the complete pytest test suite (Phases 1-6)
python -m pytest -v

# 2. Generate & validate production submission/H5_visit_list.csv
python -m scripts.generate_visit_list

# 3. Run Phase 5 determinism, dev-truth comparison, and isolated evaluator check
python -m scripts.validate_phase5

# 4. Inspect individual pipeline stages (optional)
python -m scripts.profile_data
python -m scripts.audit_cleaning
python -m scripts.parse_vis_rules

# 5. Start the standalone Backend Data API (localhost only)
python -m uvicorn api.data_app:app --host 127.0.0.1 --port 8001
```

Interactive OpenAPI docs when the Data server is running: `http://127.0.0.1:8001/docs`.

### Official Evaluator (Isolated Data-Module Check)

`FULL_CODE/pack/evaluate.py` requires `H5_answers.jsonl` alongside `H5_visit_list.csv`. Running `python -m scripts.validate_phase5` evaluates `H5_visit_list.csv` against `data/dev_truth.jsonl` inside `submission_dev/` using `FULL_CODE/pack/sample_submission/H5_answers.jsonl` strictly as an isolated placeholder for Akhil's QA file:

```powershell
Set-Location ..
python FULL_CODE\pack\evaluate.py --submission submission_dev --truth data\dev_truth.jsonl --out debug_outputs\phase6_eval_score.json
```

Only `visit_list_f1`, `visit_priority_accuracy`, and `visit_list_score` (`1.0000`) reflect Vidwan's Backend & Data Engineering module; full project submission requires merging Akhil's real `H5_answers.jsonl` and `H5_footprint.json`.

---

## 9. Frontend and API Integration

The AI service and Data service run as two clean, collision-free localhost FastAPI apps matching [FRONTEND_INTEGRATION_HANDOFF.md](FULL_CODE/docs/FRONTEND_INTEGRATION_HANDOFF.md) and [API_CONTRACT.md](FULL_CODE/docs/API_CONTRACT.md):

| Service | Entry Point | Bind Address | Key Endpoints |
| --- | --- | --- | --- |
| **AI Service** (Akhil) | `api.main:app` | `http://127.0.0.1:8000` | `GET /v1/health`, `POST /v1/ask`, `GET /v1/sections/{sid}` |
| **Data Service** (Vidwan) | `api.data_app:app` | `http://127.0.0.1:8001` | `GET /v1/data/health`, `GET /v1/data/ashas`, `GET /v1/data/visit-list`, `GET /v1/data/households`, `GET /v1/data/households/{household_id}`, `GET /v1/data/members/{member_id}` |
| **Frontend Web App** (Rajeev) | Vite dev server | `http://127.0.0.1:3000` | Configured via `VITE_AI_API_BASE_URL` (`:8000`), `VITE_DATA_API_BASE_URL` (`:8001`), CORS restricted to `http://localhost:3000` and `http://127.0.0.1:3000` (never wildcard `*`). |

`POST /v1/ask` accepts both `{"question": "..."}` and frontend `{"question_text": "...", "member_id": "..."}` payloads (2–1000 chars) and returns `answer_text`, `cited_section_ids`, `citations` (`{id, title}`), `escalate`, `refused`, `route`, `urgency`, `category`, `latency_ms`, `redirect_target`, `metadata`, and the mandatory notice: `"Clinician-assisting tool based on the provided protocols. It does not replace the ANM or MO."`

The checked-in AI OpenAPI specification is stored at `FULL_CODE/api/openapi.json` (`H5_LAZY_LOAD=1` supported for schema export and mocked API tests without loading weights).

---

## 10. Technology Stack

- **Runtime Environment (tested local AI + Data):** Windows 11 x64 (`Windows-11-10.0.26300-SP0`), **Python `3.13.14`** (`.venv`, 64-bit CPU, AVX2)
- **Backend & APIs:** `fastapi>=0.115,<1.0`, `uvicorn>=0.30,<1.0`, `pydantic>=2.7,<3.0`, `pandas>=2.2,<3.0`, `numpy>=1.26,<3.0`, `httpx>=0.27,<1.0`, `pytest>=8.0,<10.0`
- **Offline AI / RAG Runtime (no runtime `torch`, `transformers`, `sentence-transformers`, or `optimum`):**
  - `onnxruntime>=1.19,<2.0` + `tokenizers>=0.20,<2.0` (`intfloat/multilingual-e5-small` float32 ONNX)
  - `faiss-cpu>=1.8,<2.0` + `rank-bm25>=0.2.2` + `rapidfuzz>=3.9,<4.0`
  - `llama-cpp-python>=0.3.19` (`Qwen2.5-0.5B-Instruct` Q4_K_M GGUF, CPU-only AVX2 build)
  - `psutil>=6.0,<8.0` (Windows working-set RAM measurement)
- **Frontend:** React `^19.3.1`, TypeScript `^7.0.2`, Vite `^8.4.4`, `react-router-dom ^7.18.7`, `lucide-react`, Vitest `^5.1.2`

---

## 11. Windows Installation and Setup

> **Python Version Note:** Full end-to-end AI + Data verification on this machine ran on **Python `3.13.14`** in `.venv` with the official `llama-cpp-python==0.3.19` CPU AVX2 wheel (`py3-none-win_amd64`). Earlier team notes also reference **Python `3.11` (`>= 3.9`)** for the standalone Data Engine and **Python `3.12.6`** in [BUILD_PROMPTS.md](FULL_CODE/docs/ai_usage/BUILD_PROMPTS.md).

### Step 1 — Create/Activate Python Virtual Environment (from project root)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks script activation, run once per terminal:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### Step 2 — Install Backend & Offline AI Dependencies

```powershell
python -m pip install -r FULL_CODE\requirements.txt
```

If your Windows CPU lacks AVX-512 and requires the prebuilt CPU wheel for `llama-cpp-python`:

```powershell
python -m pip install llama-cpp-python==0.3.19 --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu --only-binary=llama-cpp-python
```

### Step 3 — Load Offline Environment Variables

Run once per terminal from project root:

```powershell
. .\FULL_CODE\env.ps1
```

This activates `.venv` and sets `PYTHONUTF8="1"`, `HF_HUB_OFFLINE="1"`, `TRANSFORMERS_OFFLINE="1"`, and `HF_HUB_DISABLE_TELEMETRY="1"`.

### Step 4 — Install Frontend Dependencies (optional, for UI)

```powershell
Set-Location FULL_CODE\frontend
npm install
```

---

## 12. Model and Data Requirements

`data/`, `models/`, and `.venv/` are **local-only, git-ignored resources** (`*.onnx` and `*.gguf` are excluded in `.gitignore`) and are **not committed to Git or included in the submission ZIP**.

### Data Placement (`<project_root>/data/`)

Place the synthetic hackathon files under `data/`:
- `data/protocols/` — nine Markdown protocol files (`01_ANC`, `02_IMM`, `03_ESC`, `04_HBNC`, `05_NUT`, `06_NCD`, `07_CHD`, `08_SCP`, `09_VIS`)
- `data/ashas.csv`, `data/households.csv`, `data/household_register.csv`
- `data/questions_dev.csv`, `data/dev_truth.jsonl`, `data/dev_truth_visit_list.csv`, `data/dev_truth_visit_scope.csv`
- `data/questions_test.csv` (`200` test questions)

### Local Model Placement (`<project_root>/models/`)

Required runtime files verified in `FULL_CODE/config.py`:
- **Qwen LLM (GGUF):** `models/Qwen__Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf` (`468.64 MiB`)
- **Multilingual E5 Embeddings (ONNX):** `models/e5_onnx/model_int8.onnx` (`112.63 MiB`, quantized int8 preferred automatically by `FULL_CODE/config.py` when present) or `models/e5_onnx/model.onnx` (`448.43 MiB`, float32 fallback; configurable via `H5_EMB_ONNX`), together with `models/e5_onnx/tokenizer.json` (`16.29 MiB`).

While online (one-time setup), download the pinned Hugging Face weights using:

```powershell
python -m pip install huggingface_hub
python FULL_CODE/pack/download_models.py --dir models
```

`FULL_CODE/pack/download_models.py` caches `Qwen/Qwen2.5-0.5B-Instruct-GGUF` (`qwen2.5-0.5b-instruct-q4_k_m.gguf`) and `intfloat/multilingual-e5-small` (`model.safetensors`, tokenizer, config) into `models/`. `FULL_CODE/scripts/quantize_e5.py` generates the quantized `models/e5_onnx/model_int8.onnx` (`112.63 MB`) used in `submission/H5_footprint.json` (`597.6 MB` total model footprint), while `model.onnx` (`448.43 MiB`) serves as an automatic float32 fallback when `model_int8.onnx` is absent (producing identical deterministic escalation, refusal, and citation outputs). Verify offline readiness with:

```powershell
Set-Location FULL_CODE
python -m scripts.check_env
```

---

## 13. Running the Complete Application

Open separate terminals (each with `. .\FULL_CODE\env.ps1` run from project root):

1. **Terminal 1 — Offline AI Service (`127.0.0.1:8000`):**
   ```powershell
   Set-Location FULL_CODE
   python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
   ```
   *(Use single worker—no `--workers`—so GGUF and ONNX models load once. Optional lite mode without LLM: `$env:USE_LLM = "0"`.)*
2. **Terminal 2 — Backend Data Service (`127.0.0.1:8001`):**
   ```powershell
   Set-Location FULL_CODE
   python -m uvicorn api.data_app:app --host 127.0.0.1 --port 8001
   ```
3. **Terminal 3 — Frontend Web App (`127.0.0.1:3000`):**
   ```powershell
   Set-Location FULL_CODE\frontend
   npm run dev
   ```
4. **CLI Single-Question Check (from `FULL_CODE\`):**
   ```powershell
   python -m scripts.ask "3rd ANC kab hota hai?" "baby ko jhatke aa rahe hai"
   ```

---

## 14. Rebuilding the RAG Index

Prebuilt index artifacts (`FULL_CODE/index/faiss.index` and `FULL_CODE/index/sections.json`, `0.29 MiB`, `107` leaf sections, `384`-dim) are included. To rebuild from `data/protocols/*.md`:

```powershell
Set-Location FULL_CODE
python -m scripts.parse_check
python -m ai.build_index
```

Expected output: `107 sections indexed, dimension 384`.

---

## 15. Running Tests and Development Evaluation

Run from `FULL_CODE/` (with `data/` and `models/` present locally):

```powershell
# Complete pytest suite (Data Phases 1-6 + AI/RAG + API + Submission scripts)
python -m pytest -v

# Emergency escalation gate (must achieve 100% recall, <= 20% false escalations)
python -m scripts.danger_dev_check

# Full 40-question dev RAG evaluation + official evaluate.py scorer
python -m scripts.eval_pipeline_dev

# Verify strict package layout & submission bundle
python -m scripts.check_h5_package

# Lint & formatting check (excludes pack/, frontend/, index/; allows E501 in api/multilingual_sections.py & ai/danger_rules.py so verbatim protocol quotes and reviewed translations remain one-per-line)
ruff check FULL_CODE && ruff format --check FULL_CODE

# Prompt 5 split dev runner & format validator
python -m scripts.run_questions --split dev
python -m scripts.validate_submission --split dev
Set-Location ..
python FULL_CODE\pack\evaluate.py --submission submission_dev --truth data\dev_truth.jsonl

# Data module Phase 5 determinism & isolated evaluator check
Set-Location FULL_CODE
python -m scripts.validate_phase5

# Frontend unit tests & typecheck
Set-Location frontend
npm run typecheck
npm test
```

---

## 16. Generating and Validating Submission Files

Run from `FULL_CODE/` (`scripts.footprint` runs last):

```powershell
# 1. Generate & validate 200 test answers -> ../submission/H5_answers.jsonl
python -m scripts.run_questions --split test
python -m scripts.validate_submission --split test

# 2. Generate & validate full-register visit list -> ../submission/H5_visit_list.csv
python -m scripts.generate_visit_list

# 3. Measure offline CPU/RAM/disk footprint -> ../submission/H5_footprint.json + FULL_CODE/footprint_details.json
python -m scripts.footprint
```

Supporting export utilities (from `FULL_CODE/`):

```powershell
# Export offline rules bundle (uses --draft while APPROVED_BY/APPROVED_ON are blank)
python -m scripts.export_rules --draft

# Export AI OpenAPI schema cleanly with lazy model loading
python -m scripts.export_openapi
```

Final committed submission artifacts sit at `<project_root>/submission/`:
- `submission/H5_answers.jsonl` (`200` lines, UTF-8, LF endings)
- `submission/H5_visit_list.csv` (`member_id,due_item,priority`, `346` data rows)
- `submission/H5_footprint.json`

---

## 17. Evaluation Results

### Development Benchmark (`data/questions_dev.csv`, 40 Questions)

Latest verified evaluation on `final/h5-submission` (printed by `scripts.danger_dev_check`, `scripts.eval_pipeline_dev`, `scripts.validate_phase5`, and `FULL_CODE/pack/evaluate.py`):

| Evaluation Run | Primary Score | Gate | Escalation Recall | False Escalation Rate | Refusal Accuracy | Citation Accuracy | Key Fact Coverage | Visit List Score |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline (`FULL_CODE/pack/baseline/baseline.py --split dev`, historical log) | `0.3068` | `FAIL` | `0.6000` (6/10) | `0.0333` | `0.8667` | `0.3529` | `0.4118` | `0.6154` |
| Isolated AI Pipeline (`python -m scripts.eval_pipeline_dev`, no visit list) | `0.8456` | `PASS` | `1.0000` (10/10) | `0.0000` (0/30) | `1.0000` | `1.0000` | `0.9706` | `0.0000` |
| **Combined Dev Submission (`FULL_CODE/pack/evaluate.py` on dev AI + VIS outputs)** | **`0.9956`** | **`PASS`** | **`1.0000` (10/10)** | **`0.0000` (0/30)** | **`1.0000`** | **`1.0000`** | **`0.9706`** | **`1.0000`** |

- **Emergency Dev Gate (`python -m scripts.danger_dev_check`):** `recall 10/10`, `false escalations 0/30 (0%)`, `Dev gate OK`.
- **Data-Engine Visit List (`submission/H5_visit_list.csv`):** `visit_list_f1 = 1.0000`, `visit_priority_accuracy = 1.0000`, `visit_list_score = 1.0000` (`346` whole-register data rows).
- **Test-Split Validation (`data/questions_test.csv`, `200` questions):** `OK: 200 answers, format valid` (`54` escalated, `32` refused).
- **Test-Question Phrasing Note:** After reviewing the wording of the test questions (never their answers), we added protocol-grounded danger-sign phrasings; each is quoted from the ESC document and covered by synthetic tests.
- **Scope Caveat:** Development metrics measure performance on the 40 public development questions only and **do not represent hidden-test evaluation scores**, as hidden test ground truth is unavailable.

---

## 18. Hardware Footprint and Offline Performance

Measured over all `200` test questions in `data/questions_test.csv` via `python -m scripts.footprint` (`Windows-10-10.0.26300-SP0`, `Intel64 Family 6 Model 186 Stepping 3`, `12` logical CPUs, `Python 3.11.9`):

| Metric | Final Submission Value (`submission/H5_footprint.json` / `footprint_details.json`) |
| --- | --- |
| Models | `Qwen2.5-0.5B-Instruct q4_k_m (GGUF)`, `multilingual-e5-small ONNX (model_int8.onnx)` |
| Total Model Size on Disk | **`597.6 MB`** (`llm_gguf`: `468.64`, `e5_onnx` int8: `112.63`, `e5_tokenizer`: `16.29`; index: `0.29` MiB) |
| Peak Process RAM | **`1110.0 MB`** (`psutil` `peak_wset`) |
| Median CPU Latency | **`3713.88 ms`** (`H5_LLM_THREADS = 4`, `H5_EMB_THREADS = 2`) |
| P95 CPU Latency | **`7083.22 ms`** |
| Mean CPU Latency | **`2999.25 ms`** (`model load time`: `2762.0 ms`) |
| Offline Mode | **`true`** (`torch_imported: false`, `transformers_imported: false`) |

*Footprint note:* `submission/H5_footprint.json` and `FULL_CODE/footprint_details.json` report **`3713.88 ms`** median CPU latency across the 200 test questions using `model_int8.onnx` (`peak_wset = 1110.0 MB`, `model_size_mb = 597.6`, `Python 3.11.9`). During Part 1 dev validation with float32 `model.onnx` on `Python 3.13.14` (`40` dev questions in `submission_dev_rag/score.json`), `eval_pipeline_dev` measured `model_size_mb = 933.4`, `peak_ram_mb = 1388.9`, and `median_latency_ms_cpu = 2834.79` (`0.9956` combined `evaluate.py` dev score).

### Measured Android Physical-Device Footprint

- **Latest Verified Device (OnePlus `CPH2491`, Android 16, `arm64-v8a`, Airplane Mode):**
  - Cold app launch: **`1736 ms`** (`1519 ms` in Airplane Mode); warm launch: **`102 ms`**.
  - Memory (`dumpsys meminfo`): **`556,509 KB` (`543.5 MiB`)** pre-AI PSS; **`1,297,340 KB` (`1.24 GiB`)** post-AI PSS (`1,526,732 KB` / `1.46 GiB` RSS) with `Qwen2.5-0.5B` + `E5` loaded.
  - Offline AI latencies: **`7 ms`** pre-LLM danger escalation (`ESC-2.1`), **`17 ms`** out-of-scope refusal (`SCP-1.2`), **`9143 ms`** full grounded protocol answer (`ANC-1.2`).
- **Earlier Baseline Device (Motorola Moto G64 5G, `11.35 GiB` RAM, Android 15):**

| Metric | Previously Recorded Hardware Value (`org.chandrapuri.swasthyasaathi` Debug APK) |
| --- | --- |
| Debug APK Size | **`1,206,870,844` bytes (`1,150.96 MiB` / `1.12 GiB`)** — latest static build SHA-256 `D3E2D9503DD137B3AA8F13EAF5353EC6E4E7B7AF2C296B28D475627C402FE19F` (includes Qwen GGUF + E5 `int8` ONNX + Vosk Telugu + `tel.traineddata` + `arm64-v8a` JNI) |
| Cold App Launch | **`2504 ms`** (`am start -W` cold launch, earlier Moto G64 benchmark) |
| On-Device AI Init (`SwasthyaAi`) | **`5972–6351 ms`** (warm cached unpack `4 ms`, E5 ONNX load `4487 ms`, retriever `115 ms`, Qwen GGUF `mmap` `1132 ms`) |
| Offline Q&A / Gate Latency | **`6–16 ms`** pre-LLM danger escalation / OOS refusal; **`~16.4 s`** full Qwen2.5-0.5B answer generation (`100%` offline Airplane Mode) |
| Memory Footprint (`dumpsys meminfo`) | **`1,549,065 kB` (`1.48 GiB`) `TOTAL PSS`**, **`1,698,892 kB` (`1.62 GiB`) `TOTAL RSS`**, **`1609.7 MB` `peak_hwm_mb`** |
| Device Compatibility Boundary | Previously measured on **`12 GB` RAM** Moto G64; **NOT tested on `2–4 GB` RAM low-end phones**. `SwasthyaAiEngine` now falls back gracefully to grounded extractive protocol answers when Qwen GGUF cannot load under low memory. |

---

## 19. Limitations, Privacy & Known Issues

- **Clinician-assisting only:** Swasthya Saathi is a reference assistant built strictly for simplified synthetic protocols and does **not** diagnose conditions, prescribe medications, replace ANM/Medical Officer clinical judgement, or support real-world clinical deployment.
- **Synthetic & simplified data:** All households, ASHAs, test questions, and protocol documents are simplified synthetic hackathon artifacts (`2026-10-26` fixed clock).
- **Known Issue — Draft Clinical Approval (`UNAPPROVED_DRAFT`):** `FULL_CODE/rules_bundle.json`, `FULL_CODE/ai/danger_rules.py`, `FULL_CODE/ai/scope.py`, and `VIS` metadata keep blank `APPROVED_BY = ""` and `APPROVED_ON = ""` pending clinician review and signature.
- **Known Issue — Multilingual Translations Need Native & Clinical Review:** AI-assisted Hindi, Hinglish, Telugu, and Tenglish summaries across `107` protocol sections and UI strings are unverified drafts awaiting native-speaker and clinical review.
- **Known Issue — Hospital Contact & Optional Online Twilio Path:** No hospital phone number is hardcoded in source (`MEDSHIELD_HOSPITAL_PHONE` / `VITE_HOSPITAL_PHONE` default empty; never defaults to `108`). When empty, UI call/SMS actions display `"Set the hospital number in Settings"` and do not dial. Optional cloud voice calling via Twilio is disabled by default unless `MEDSHIELD_TELEPHONY_PROVIDER=twilio` and all `TWILIO_*` + `MEDSHIELD_PUBLIC_BASE_URL` env vars are configured; when enabled, it transmits patient name, village, and danger sign to Twilio (a US cloud service), so it is strictly for supervised demos and not offline deployment.
- **Known Issue — Non-English Edge Cases & Device Memory Bounds:** In the 200-question test run (`54` escalated, `32` refused), `1` of `16` Devanagari queries returned `refused: true` under conservative retrieval/scope gating. Android physical benchmarks come from `12 GB` RAM devices (`CPH2491` / Moto G64); `2–4 GB` RAM phones fall back to extractive protocol answers if Qwen GGUF cannot load cleanly.
- **Model disk footprint:** Core AI models require `597.6 MB` (`model_int8.onnx` + `Qwen2.5-0.5B` GGUF) or `933.4 MB` (`model.onnx` float32 fallback); full Android debug APK (`1,206,870,844` bytes) also bundles Vosk speech models (`~122 MiB` Telugu/Hindi), Tesseract `tel.traineddata`, and ML Kit/ONNX/llama.cpp native libraries.

---

## 20. Future Improvements

1. Obtain authorized clinician sign-off to populate `APPROVED_BY` and `APPROVED_ON` and export a signed rules bundle (`python -m scripts.export_rules`).
2. Benchmark Android APK memory and Q&A latency directly on target `2–4 GB` RAM low-end phones and conduct native-speaker clinical review of Telugu/Hindi translations.
3. Add persistent encrypted SQLite (`SQLCipher`) key storage and external Android release keystore signing (`signingConfig`) before any field pilot.
4. Expand Devanagari in-scope paraphrase testing to verify remaining edge-case queries do not unnecessarily fall back to refusal.

---

## 21. Android APK Build & Reproducibility (`FULL_CODE/frontend/android/`)

Large model binaries, Android NDK build intermediates, and APKs are git-ignored. To reproduce the standalone offline **MedShield** debug APK after cloning:

```powershell
# 1. Generate offline SQLite JSON package -> FULL_CODE/frontend/public/offline/data_package.v1.json
Set-Location FULL_CODE
python -m scripts.build_offline_package

# 2. Export offline AI rules bundle, FAISS vectors, E5 vocab, and copy ONNX + GGUF into Android assets/ai/
python -m scripts.prepare_android_ai_assets

# 3. Compile libswasthya_llama.so (arm64-v8a) via Android NDK + CMake
powershell -ExecutionPolicy Bypass -File scripts\build_android_llama.ps1

# 4. Place the Vosk Telugu model (vosk-model-small-te-0.42, Apache-2.0) into:
#    FULL_CODE/frontend/android/app/src/main/assets/vosk-model-small-te/
#    and the Vosk Hindi model (vosk-model-small-hi-0.22, Apache-2.0, 42.4 MB,
#    SHA-256: 7c50a10866889f0ac21d912c20537a055a597ed09fc1d3e5bcd798f9f0017e48) from
#    https://alphacephei.com/vosk/models/vosk-model-small-hi-0.22.zip into:
#    FULL_CODE/frontend/android/app/src/main/assets/vosk-model-small-hi/
#
#    And place Tesseract Telugu fast traineddata (Apache-2.0, 2,769,654 bytes,
#    SHA-256: d10691fddd5b67802e1c12800ebb321d3b8bcd8d24a2ac3ff206f93188c04ab5) from
#    https://github.com/tesseract-ocr/tessdata_fast/raw/main/tel.traineddata into:
#    FULL_CODE/frontend/android/app/src/main/assets/tessdata/tel.traineddata

# 5. Build frontend bundle, sync Capacitor, and assemble debug APK
Set-Location frontend
npm install
npm run build
npx cap sync android
Set-Location android
.\gradlew.bat assembleDebug --no-daemon
```

Output APK: `FULL_CODE/frontend/android/app/build/outputs/apk/debug/app-debug.apk` (physical-device memory, latency, and cold-boot benchmarks must be recorded directly on target Android hardware; see Section 22).

---

## 22. MedShield V2 Field Operations & Release Readiness

The Android application (`org.chandrapuri.swasthyasaathi`, display name **MedShield**) integrates **V2 Phases 1–7** offline field operations atop SQLite schema `user_version = 7` and Rajeev's Deep Twilight / true-black UI hierarchy (`2a498ed`):

| Module | Capability (100% Offline-Capable) | Key Verification / Constraints |
| --- | --- | --- |
| **Phase 1–2: Explainability & Follow-ups** | Deterministic `VIS-1.0` visit explanations (`rule_id`, `rule_version`, `UNAPPROVED_DRAFT`, `Human Review Required`), member data-quality warnings, follow-up task lifecycle, append-only `care_event` timelines, and `@capacitor/local-notifications` reminders | Preserves `39/39` dev-truth and `346/346` VIS parity; reminders persist across force-stop and cancel automatically when tasks complete. |
| **Phase 3: Offline Multilingual Document OCR** | Private internal document capture/selection + bundled offline OCR (`ML Kit` Latin for English, `ML Kit` Devanagari for Hindi, `Tesseract 4` `tel.traineddata` for Telugu) + human-verification gate (`UNVERIFIED` -> `CONFIRMED` / `CORRECTED` / `REJECTED`) -> verified-only follow-up creation | Original images never overwritten; base `member` register columns are never auto-mutated from OCR. |
| **Phase 4–5: Geographic Household Planning** | Offline device GNSS capture + accuracy/timestamp, authorized manual coordinate correction, `LOCATION_MISSING` tracking, offline spatial SVG canvas map with zoom/pan/filters, Haversine clustering, priority-safe routes (`P1 -> P2 -> P3 -> No Due`), manual stop reordering, live member/task rollups | Computes straight-line WGS84 distance only (`not road distance`); no online map tiles or external routing calls. |
| **Offline Sync & Device Auth** | `PBKDF2-SHA256` (`100,000` iterations, random 16-byte salt) offline ASHA authentication + idempotent sync queue (`/v1/data/sync/batch`, `POST` with `X-Sync-Token` / `Authorization: Bearer`) | `network_security_config.xml` disables global cleartext HTTP (`cleartextTrafficPermitted="false"`), allowing HTTP only for explicit local/mDNS development hosts; untrusted public HTTP URLs are rejected client-side. |
| **Medicine Reference, Low Risk & Floating Ask AI** | `Maps` in bottom nav (`Overview`, `Houses`, `Maps`, `Alerts`, `More`), `Medicine` in `More` (6 daily-life illnesses with Adult + Child dosages, inline expand, English/Hinglish/Hindi), static protocol-backed `Low Risk` section (`6` `ANS` dev cases), and floating `Ask AI` launcher directly above `More` | 100% offline with zero LLM calls for static Medicine/Low Risk cards; `Ask AI` opens `/asha/assistant` and hides on keyboard open or inside chat. |

### Security, Governance & Release Caveats
1. **Unencrypted Local SQLite (`no-encryption`):** Device SQLite storage relies on Android OS app-private sandboxing (`/data/data/org.chandrapuri.swasthyasaathi`) without SQLCipher database encryption. `AndroidManifest.xml` sets `android:allowBackup="false"` and `proguard-rules.pro` defines `@CapacitorPlugin`/`@PluginMethod`/JNI keep rules; external release keystore signing (`signingConfig`) must still be configured outside Git prior to public Play/production distribution.
2. **Clinical Governance:** `FULL_CODE/rules_bundle.json` and `VIS` priority metadata remain **`UNAPPROVED_DRAFT`** (`APPROVED_BY = ""`, `APPROVED_ON = ""`). No automated rule output substitutes for ANM / Medical Officer judgement.
3. **Frontend & Python Verification Suites:** Run `npx vitest run` in `FULL_CODE/frontend/`, `.\gradlew.bat :app:testDebugUnitTest`, `python -m pytest -q` and `python -m scripts.check_h5_package` in `FULL_CODE/`. To reproduce the official HC-05 dev score (`0.9956`, `ESCALATION GATE: PASS`), run `python FULL_CODE\pack\evaluate.py --submission submission_dev --truth data\dev_truth.jsonl` at the repository root.

---

## 23. AI Usage, Pre-Built Code, Licences & Originality Declaration (Rule 12)

### Environment Variables (`FULL_CODE/.env.example`)
Copy `FULL_CODE/.env.example` to `.env` for local runs. Never commit `.env`, real phone numbers, or real credentials.

| Variable | Default / Example | Purpose & Privacy Note |
| --- | --- | --- |
| `USE_LLM` | `1` (`0` disables GGUF phrasing) | Toggle local Qwen GGUF phrasing in `api/ai_routes.py` |
| `H5_LLM_THREADS` | `4` | CPU thread count for `llama-cpp-python` (`FULL_CODE/config.py`) |
| `H5_EMB_THREADS` | `2` | CPU thread count for `E5Onnx` (`FULL_CODE/config.py`) |
| `H5_EMB_ONNX` | Auto (`model_int8.onnx` if present, else `model.onnx`) | Override ONNX file in `models/e5_onnx/` |
| `H5_LAZY_LOAD` | `0` (`1` skips model init at startup) | Lightweight mode for OpenAPI export & mocked tests |
| `ALLOWED_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Explicit CORS origins for AI & Data FastAPI apps |
| `SWASTHYA_SYNC_SECRET` | Local ephemeral/dev secret | HMAC token signing for `/v1/data/sync/*` |
| `MEDSHIELD_HOSPITAL_PHONE` | `""` (empty by default) | Optional facility hospital number; if empty, UI shows `"Set the hospital number in Settings"` and does not dial (never defaults to `108`) |
| `MEDSHIELD_TELEPHONY_PROVIDER` | `""` (disabled; optional `twilio` or `mock`) | Optional voice telephony backend (`api/voice_call_service.py`) |
| `MEDSHIELD_PUBLIC_BASE_URL` | `""` | Public HTTPS webhook base URL required when `twilio` provider is enabled |
| `MEDSHIELD_MOCK_INTERACTIVE` / `MEDSHIELD_MOCK_CALL_OUTCOME` | `0` / `success` | Deterministic simulation controls when `mock` provider is active |
| `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` / `TWILIO_FROM_NUMBER` | `""` (empty by default) | **Optional online cloud path (supervised demos only):** disabled unless explicitly set; sends patient name, village, and danger sign to Twilio (US cloud service), so do not enable for offline deployments |
| `VITE_HOSPITAL_PHONE` | `""` (empty by default) | Optional frontend build-time hospital number override |
| `VITE_AI_API_BASE_URL` / `VITE_DATA_API_BASE_URL` | `http://127.0.0.1:8000` / `:8001` | Localhost API base URLs for Vite dev server |
| `PYTHONUTF8` | `1` | Enforce UTF-8 I/O on Windows |
| `HF_HUB_OFFLINE` / `TRANSFORMERS_OFFLINE` | `1` / `1` | Enforce zero outbound Hugging Face network access |

### AI Coding Assistants Used
- **AI Coding Assistants:** **Google Antigravity**, **Anthropic Claude**, and **OpenAI ChatGPT** (architecture diagram image) were used to assist with boilerplate, refactoring, test generation, UI layout, and documentation. Prompt specs and coding rules are preserved in [AGENT_RULES.md](FULL_CODE/docs/ai_usage/AGENT_RULES.md) and [BUILD_PROMPTS.md](FULL_CODE/docs/ai_usage/BUILD_PROMPTS.md). All clinical danger rules, VIS logic, and evaluation outputs were verified deterministically against the 9 protocol documents and `FULL_CODE/pack/evaluate.py`.

### Pre-Built Code, Open-Source Libraries & Licences

| Component | Source / Purpose | Licence / Terms |
| --- | --- | --- |
| **Hackathon Starter Pack** | `FULL_CODE/pack/` (`PACK_README.md`, `evaluate.py`, `baseline/baseline.py`, `download_models.py`, `sample_submission/`, `FULL_CODE/docs/MODELS.md`) | Provided HC-05 organiser starter pack |
| **Qwen2.5-0.5B-Instruct (Q4_K_M GGUF)** | `Qwen/Qwen2.5-0.5B-Instruct-GGUF` local phrasing model | **Apache-2.0** |
| **Multilingual-E5-Small (ONNX)** | `intfloat/multilingual-e5-small` dense retriever embeddings | **MIT** |
| **Vosk Offline Speech Models** | `vosk-model-small-en-in`, `vosk-model-small-hi-0.22`, `vosk-model-small-te-0.42` | **Apache-2.0** |
| **Tesseract Telugu OCR (`tel.traineddata`)** | `tesseract-ocr/tessdata_fast` offline Telugu document OCR | **Apache-2.0** |
| **Google ML Kit** | Android on-device Latin & Devanagari OCR | **Google ML Kit / Play Services Terms** |
| **llama.cpp / `llama-cpp-python`** | CPU GGUF inference engine (desktop & Android JNI) | **MIT** |
| **FAISS (`faiss-cpu`)** | Exact dense vector index (`IndexFlatIP`) | **MIT** |
| **ONNX Runtime / HuggingFace `tokenizers`** | Offline CPU ONNX execution & tokenization | **MIT** / **Apache-2.0** |
| **FastAPI / Uvicorn / Pydantic / Pandas / NumPy / Pytest** | Python API & data pipeline stack | **MIT** / **BSD-3-Clause** |
| **React / TypeScript / Vite / Capacitor / Vitest / `sql.js`** | Web & Android UI, tests, and local SQLite runtime | **MIT** / **Apache-2.0** |

### Originality Declaration
All MedShield / Swasthya Saathi application code, deterministic danger-sign rules, VIS prioritization engine, offline Android native AI/voice/OCR bridges, and UI were built specifically for **ZENITH '26 (HC-05)**. No application code was reused from past projects, other hackathons, or other teams.

---

## How this repository follows the Participant Coding Guidelines

| Guideline | Concrete Evidence & Repository Paths |
| --- | --- |
| **Rule 1 — Readable, clean code** | Configured via [FULL_CODE/pyproject.toml](FULL_CODE/pyproject.toml) (`line-length = 120`, `E/F/W/B/I` rules, zero `ruff check .` or `ruff format --check .` issues); documented `E501` exceptions strictly for one-line protocol quotes/translations in `api/multilingual_sections.py` and `ai/danger_rules.py`; modular helpers in `FULL_CODE/data_engine/vis_parser.py` and `FULL_CODE/api/sync_store.py`. |
| **Rule 2 — Organised for change** | Clear separation of layers: `FULL_CODE/ai/` (safety & RAG), `FULL_CODE/data_engine/` (VIS cleaning & scheduling), `FULL_CODE/api/` (FastAPI services + extracted SQLite schema in `FULL_CODE/api/sync_schema.sql`), `FULL_CODE/gateway/`, `FULL_CODE/frontend/`, `FULL_CODE/pack/`, `FULL_CODE/scripts/`, `FULL_CODE/tests/`, and indexed `FULL_CODE/docs/README.md` (`docs/reports/`, `docs/ai_usage/`). |
| **Rules 3–4 — Secrets, user data & input/CORS hardening** | `.gitignore` blocks `.env`, `data/`, `models/`, `*.sqlite*`, and weights; [FULL_CODE/.env.example](FULL_CODE/.env.example) provides empty/dummy defaults only (`MEDSHIELD_HOSPITAL_PHONE` defaults empty); `ALLOWED_ORIGINS` enforces explicit non-wildcard CORS allow-lists in `api/main.py` and `api/data_app.py`; `AskIn` validates `question` (2–1000 chars) and `member_id` (<= 64 chars); parameterized `?` SQLite queries in `api/sync_store.py`; `FORBIDDEN_CREDENTIAL_KEYS` payload rejection tested in `FULL_CODE/tests/test_security_inputs.py`. |
| **Rule 12 — Documentation & originality** | Complete setup, Quick start, architecture, dev/test metrics, footprint tables, [FULL_CODE/docs/README.md](FULL_CODE/docs/README.md), and Section 23 AI coding assistants, model/library licences table, preserved starter pack in `FULL_CODE/pack/`, and originality declaration. |

---

## Field features added after submission (19 Dec)

Added on branch `feat/previsit-brief-and-quiz` without modifying submitted evaluation artifacts (`submission/`, `FULL_CODE/pack/`, `ai/`, `api/`):

- **Pre-visit brief (`FULL_CODE/frontend/src/features/previsit/`):** Deterministic offline pre-visit checklist sheet opened via **Brief** on visit rows and household members (`Why today` via `buildVisitExplanation`, verbatim protocol checklists from `FULL_CODE/index/sections.json` via `fieldContent.json`, cohort-specific danger signs, last recorded readings paired with verbatim protocol thresholds, `Fix in record` data-quality flags, and clickable leaf section IDs).
- **Two-minute daily quiz & supervisor summary (`FULL_CODE/frontend/src/features/quiz/`):** Deterministic 5-question/day spaced-repetition quiz (Leitner boxes 1–3, topic preference matched to today's visit list, phone-local progress without patient identifiers, 7-day accuracy & 3 weakest topics summary on the `More` screen) supporting `en`, `hi`, `hinglish`, `te`, and `tenglish` with one-tap `"Show original (English protocol)"`.
- **Offline Read Aloud (`ReadAloudPlugin.java`, `FULL_CODE/frontend/src/services/readAloud.ts`):** Native Android `TextToSpeech` + web `speechSynthesis` fallback (`en-IN`, `hi-IN`, `te-IN`, and `en-IN` for Roman scripts) with explicit `"Voice not installed for <language> – showing text"` fallback.
- **Draft & translation status:** Both features carry **`Protocol excerpts – draft, pending clinician review`**; non-English quiz items carry **`AI-assisted translation – pending native-speaker and clinician review`** (`quiz_translations.csv` status `ai_assisted_pending_review`).
- **APK build caveat:** `npm run build` and `npx cap sync android` completed; `.\gradlew.bat assembleDebug --no-daemon` could not run on this build machine because Android SDK (`ANDROID_HOME`) is not installed locally.
