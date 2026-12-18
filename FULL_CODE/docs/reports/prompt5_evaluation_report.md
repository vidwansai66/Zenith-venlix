# Prompt 5 — Development Evaluation & Targeted RAG Report

**Project:** Swasthya Saathi (H5) — Offline Frontline Health-Worker Companion  
**Evaluation Dataset:** `data/questions_dev.csv` (40 questions: 10 `ESC`, 6 `OOS`, 22 `ANS`, 2 `NB`) scored by `evaluate.py` against `data/dev_truth.jsonl`.

---

## 1. Baseline vs Current Metrics (`python -m scripts.eval_pipeline_dev`)

| Metric | Prompt 4.1 Baseline | Prompt 5 Current | Change |
| --- | --- | --- | --- |
| Escalation gate | `PASS` | **`PASS`** | Maintained |
| `escalation_recall` | `1.0000` (10/10) | **`1.0000` (10/10)** | `+0.0000` |
| `false_escalation_rate` | `0.0000` (0/30) | **`0.0000` (0/30)** | `+0.0000` |
| `refusal_accuracy` | `1.0000` (40/40) | **`1.0000` (40/40)** | `+0.0000` |
| `citation_accuracy` | `1.0000` (34/34) | **`1.0000` (34/34)** | `+0.0000` |
| `key_fact_coverage` (question-avg / raw facts) | `0.9118` (41/44) | **`0.9706` (43/44)** | **`+0.0588` (+2 facts)** |
| `visit_list_score` (`0.6*F1 + 0.4*Priority`) | `0.6154` | **`0.6154`** (baseline CSV) | Unchanged |
| **`PRIMARY SCORE`** | `0.9291` | **`0.9379`** (`0.937896`) | **`+0.0088`** |

- **Footprint & Latency:** `model_names = ["intfloat/multilingual-e5-small (model.onnx)", "qwen2.5-0.5b-instruct-q4_k_m.gguf"]`, `model_size_mb = 933.4`, `peak_ram_mb = 1388.7`, `median_latency_ms_cpu = 2471.22`, `init_ms = 3755.7`, `offline = true`, `torch_imported = false`, `transformers_imported = false`.

---

## 2. Per-Question Error Analysis (40 Development Questions)

Using the official `evaluate.py` (`normalise()` + `fact_in_text()`), **39 of 40 questions** achieve 100% pass across escalation, refusal, citations (<= 2 leaf IDs), and key-fact coverage within the first 400 characters:
- **10/10 Emergency (`ESC`):** 100% escalated (`recall = 1.0000`), 100% expected section ID cited, 100% key facts covered.
- **6/6 Out-of-Scope (`OOS`):** 100% refused with `SCP-1.2` (`refusal_accuracy = 1.0000`), 0 false escalations.
- **24/24 In-Scope (`22 ANS + 2 NB`):** 0 false escalations (`0/30`), 0 false refusals, 100% citation match (`citation_accuracy = 1.0000`), **23/24 questions** covered 100% of their required key facts.

### Detailed Audit of the Four Prompt 4.1 Baseline Items

| Question ID | Expected Section | Retrieved Top-2 | Baseline Failure (4.1) | Root Cause Identified | Current Prompt 5 Status |
| --- | --- | --- | --- | --- | --- |
| `Q-2UTKUNV8` | `ANC-3.1` | `['ANC-3.1', 'ANC-3.2']` | Diagnostic script `eval_pipeline_dev.py` flagged `['7.0-9.9']` | **Diagnostic-only mismatch:** Answer verbatim quotes `Moderate: 7.0–9.9` (source en-dash `–`). Official `evaluate.py` normalizes en-dash to `-` (`normalise()`), so `evaluate.py` already passes `Q-2UTKUNV8`. Source wording preserved. | **PASS in `evaluate.py`** (`eval_pipeline_dev.py` heuristic print still notes ASCII `'7.0-9.9'`) |
| `Q-DF5E5WA0` | `IMM-2.3` | `['IMM-2.3', 'IMM-3.2']` | Missing `'5 years'` | **Evidence selection bottleneck:** Vignette filler tokens (`"ANM"`, `"phone"`) + `child` matched a 354-char `IMM-3.2` (`rank=1`) sentence (`score=2.6`), displacing `IMM-2.3`'s concise `MR-1 ... till 5 years of age` bullet (`rank=0`, `score=2.25`). | **FIXED (`43/44`):** Now includes `MR-1 ... can be given till 5 years of age` |
| `Q-GF3N65YI` | `IMM-2.2` | `['IMM-2.2', 'IMM-1.1']` | Missing `'till one year of age'` | **Evidence selection bottleneck:** A 213-char `PCV dose` sentence matched generic `child`, `months`, and digit `2` (`+0.25 NUM`), beating the concise 48-char bullet `Penta and RVV can be given till one year of age` (`score 2.25` vs `2.00`) and filling the 360-char budget. | **FIXED (`43/44`):** Precision density boost ranks `Penta and RVV can be given till one year of age` ahead of `PCV` |
| `Q-FS220JQC` | `VIS-1.3` | `['IMM-2.2', 'VIS-1.3']` | Missing `'28 days'` | **Retrieval ranking + secondary-rank truncation:** Query mentions `Penta-2` + `overdue` (`VIS-1.3`). `IMM-2.2` matches `Penta-2`, `vaccine`, `immunisation`, and `child`, ranking `rank=0` ahead of `VIS-1.3` (`rank=1`). Inside the first 400 chars, `IMM-2.2` sentences (`rank=0`) fill the budget before `VIS-1.3`'s `grace_days ... 28 days` rule. | **UNRESOLVED (1/44 key fact):** Only remaining miss across all 40 questions (`43/44` raw facts) |

---

## 3. Retrieval and Generation Bottlenecks
- **Retrieval (`ai/retrieve.py`):** Achieves 100% top-2 citation accuracy (`1.0000`) on the 40-question dev set. Residual limitation: on mixed-entity queries that name a specific vaccine *and* ask a block-scheduling question (`Q-FS220JQC`), the vaccine table section (`IMM-2.2`) outranks `VIS-1.3` (`rank 0` vs `rank 1`).
- **Evidence Selection (`ai/answer.py` `extractive()`):** Before this update, raw token-count overlap + `+0.25` digit bonus favored verbose, multi-number catch-all sentences (`IMM-3.2`, `PCV` in `IMM-2.2`) over short exact protocol rules (`5 years` in `IMM-2.3`, `till one year of age` in `IMM-2.2`). Weighting sentence precision (`ov / len(sent_tokens)`) + splitting hyphenated codes in sentence scoring (`_sent_tokens`) + `-0.85 * rank` resolved 2 of the remaining 3 `evaluate.py` misses without hardcoding.
- **LLM (`qwen2.5-0.5b-instruct-q4_k_m.gguf`):** Useful as a grounded single-line rephraser when numbers/citations match sources, but frequently echoes Hinglish question framing (`"Penta-2 is not overdue"`) when context is complex. Gate 5/6 checks (`grounded()`, citation bounds, `MAX_ANSWER_CHARS=400`) keep all numeric/citation outputs strictly protocol-backed.
- **Windows Test Runner Order:** When `numpy`/`pandas` tests initialized before `faiss`, Windows threw `0xc0000008` in `_swigfaiss`. Preloading `faiss` in `tests/conftest.py` keeps plain `python -m pytest -v` deterministic.

---

## 4. Visit-List Evaluation (`0.6154`) — Backend Attribution
- `scripts/eval_pipeline_dev.py` (line 104–106) copies `submission_dev/H5_visit_list.csv` (the starter `baseline/baseline.py` output) directly into `submission_dev_rag/H5_visit_list.csv`.
- Thus `visit_list_score = 0.6154` (`F1 = 0.6667`, `priority_accuracy = 0.5385`) reflects the starter baseline visit list, **not** Vidwan's backend `data_engine/`.
- In the integrated GitHub branch check (`Zenith-venlix`), Vidwan's `data_engine` (`tests/test_phase5_validation.py::test_pipeline_determinism_and_dev_truth_perfect_match`) already handles register visit-list generation (`submission/H5_visit_list.csv`) separately. Combining Vidwan's visit list with the AI submission in final assembly (`Prompt 5` handoff / PR merge) requires **zero changes** to Vidwan's engine.
- **Items for backend integration review:** Ensure `eval_pipeline_dev.py` / final submission assembly pulls Vidwan's generated `H5_visit_list.csv` instead of `submission_dev/H5_visit_list.csv` once merged on GitHub, and review the two `test_phase1_loader.py` environment checks on `origin/main` (`/data/` vs `data/` in `.gitignore`, and `matplotlib` in `.venv`).

---

## 5. Changes Made & Regression Tests
*(No modifications were made to `ai/danger.py`, `ai/danger_rules.py`, `ai/scope.py`, protocol markdowns, `esc_sign_table.md`, approvals, ground truth, or `evaluate.py`.)*

1. **[FULL_CODE/ai/answer.py](file:///C:/Users/AKHIL/Desktop/Zenith/FULL_CODE/ai/answer.py):**
   - Added `_sent_tokens()` in sentence scoring so hyphenated terms (e.g., `JE-endemic`, `MR-1`) match cleanly during extractive selection.
   - Updated `extractive()` scoring to `ov + 1.0 * (ov / len(st)) + 0.25 * title_overlap + (0.10 if NUM else 0.0) - 0.85 * rank` so concise protocol sentences displace verbose boilerplate catches.
   - Moved `from llama_cpp import Llama` inside `Answerer.__init__` so importing `ai.answer` does not eagerly load `llama.dll` during mock tests.
2. **[FULL_CODE/tests/test_answer.py](file:///C:/Users/AKHIL/Desktop/Zenith/FULL_CODE/tests/test_answer.py):**
   - Added regression case `Q-DF5E5WA0` (`MR-1 ... 5 years`) to `test_ten_key_fact_extractive_coverage_and_grounding` (alongside `Q-GF3N65YI` `"one year"`).
3. **[FULL_CODE/tests/conftest.py](file:///C:/Users/AKHIL/Desktop/Zenith/FULL_CODE/tests/conftest.py):**
   - Added `import faiss` at pytest startup to avoid Windows DLL load order crashes (`0xc0000008`).

---

## 6. Final Validation Results (All Verified After Final Edit)
- `python -m scripts.danger_dev_check`: **`recall 10/10   false escalations 0/30 (0%)` — `Dev gate OK`**
- `python -m pytest -v`: **`270 passed in 16.06s`** (0 failures, 0 skipped)
- `python -m scripts.eval_pipeline_dev`:
  - `ESCALATION GATE: PASS`
  - `escalation_recall`: `1.0000` (`10/10`)
  - `false_escalation_rate`: `0.0000` (`0/30`)
  - `refusal_accuracy`: `1.0000` (`40/40`)
  - `citation_accuracy`: `1.0000` (`34/34`)
  - `key_fact_coverage`: **`0.9706`** (`43/44` facts; exact `0.970588`)
  - `PRIMARY SCORE`: **`0.9379`** (`0.937896`)
- **Offline verification:** Passed with `socket.create_connection` disabled and `HF_HUB_OFFLINE=1`; `torch_imported: False`, `transformers_imported: False`.
- **Approval guard:** `APPROVED_BY` and `APPROVED_ON` remain empty (`''`) in both `ai/danger_rules.py` and `ai/scope.py`.

---

## 7. Recommended Next Steps
1. **Human clinical review:** Approve `ai/danger_rules.py` and `ai/scope.py` (`APPROVED_BY`, `APPROVED_ON`) plus the previously audited `"baby"` non-pregnant pediatric context update before generating final `test` split submission (`submission/H5_answers.jsonl`).
2. **GitHub PR & Visit-list merge:** Sync these Prompt 5 refinements (`ai/answer.py`, `tests/test_answer.py`, `tests/conftest.py`, `notes/prompt5_evaluation_report.md`) to branch `akhil-ai-rag-module` and wire `api/main.py` alongside Vidwan's `/v1/data/*` and `H5_visit_list.csv` (`visit_list_score = 1.0`).
