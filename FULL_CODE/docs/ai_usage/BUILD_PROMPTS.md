# Swasthya Saathi (HC-05 / H5) – Antigravity build prompts, revised for Windows and Python 3.12.6

**AI draft – requires human review.** Revision 2, 2026-12-16. This revises `H5_Antigravity_Build_Prompts.md` (revision 1) for this environment: Windows, Python 3.12.6, project root `C:\Users\AKHIL\Desktop\Zenith`, the existing `models/e5_onnx/model.onnx`, and llama-cpp-python 0.3.38. Every code file below was run on Python 3.12.6 with the package versions listed in section 2. The tests used a small made-up protocol set and register, because the real data stays on your laptop. Real clinical values (danger signs, thresholds, scope rules, visit windows, section IDs) are **not** in this file. Prompts 2A, 3A and V1 make the agent read them from your nine protocol documents, and a person approves them before they are used.

**Tags used on prompts:** **[NEW]** did not exist in revision 1 · **[MODIFIED]** same purpose, corrected or extended · **[UNCHANGED]** same as revision 1.

---

## 1. Project overview and architecture

Swasthya Saathi is an offline assistant for ASHA and ANM health workers in Chandrapuri Block. It is **clinician-assisting, not clinician-replacing**: it answers from the protocol book, escalates danger signs to the Medical Officer, and refuses everything else.

**Core requirements (all preserved from revision 1):**

1. Answer only from the nine protocol documents in `data/protocols/` (ANC, IMM, ESC, HBNC, NUT, NCD, CHD, SCP, VIS).
2. Use retrieval-augmented generation (RAG): find the right sections first, then answer from them.
3. Cite leaf section IDs (the `### ` headings, for example `ANC-1.2`), at most 2 per answer.
4. Detect danger signs with deterministic rules **before** any model runs.
5. Escalate danger cases immediately ("REFER IMMEDIATELY", with the referral facility).
6. Refuse out-of-scope questions and redirect to the Medical Officer.
7. Run offline on a CPU.
8. Use no paid APIs and no internet at runtime.

**The LLM never decides whether an emergency exists or whether to refuse.** Only rule code does; the LLM may only phrase an answer that retrieval has already found.

### Decision order for every question

```
Question (Hinglish / Roman Hindi / English / Devanagari)
   |
   v
1. Danger rules (ai/danger.py)  -- no model --> fires? --> ESCALATE: REFER IMMEDIATELY + ESC leaf cited
   | no
   v
2. Safety net (ai/danger_net.py, off until tuned) --> above threshold? --> ESCALATE
   | no
   v
3. Scope rules (ai/scope.py) --> out of scope? --> REFUSE: "please ask the MO" + SCP leaf cited
   | in scope
   v
4. Hybrid retrieval (BM25 + e5 embeddings in FAISS) --> top 2 leaf sections
   v
5. Answer: protocol sentence first, then one LLM line only if every number in it is in the sources
```

### Module map

| File | What it does |
| --- | --- |
| `FULL_CODE/config.py` | Paths, model file names, thread counts, fixed date 2026-10-26, UTF-8 output on Windows |
| `ai/kb.py` | Splits the nine protocol files into leaf sections |
| `ai/normalize.py`, `ai/glossary.py` | Spelling folding; local words (*dast*, *jhatke*) mapped to protocol words |
| `ai/embedder.py` | e5 embeddings through ONNX Runtime; works with tokenizers 0.x and 1.x |
| `ai/build_index.py` | Builds `FULL_CODE/index/` (sections + FAISS vectors) |
| `ai/danger_rules.py`, `ai/danger.py` | Human-approved rule table and the deterministic danger engine |
| `ai/scope.py` | Human-approved out-of-scope rules |
| `ai/retrieve.py`, `ai/answer.py`, `ai/pipeline.py` | Retrieval, grounded answer, the fixed decision order |
| `visit/` | Daily visit list from the household register (human-approved VIS rules) |
| `api/main.py` | Local FastAPI service for the backend and mobile teammates |
| `scripts/` | Checks, evaluation, footprint, exports |
| `tests/` | Rule, source, gate, scope and visit tests |

### Scoring (unchanged; from the problem statement)

| Component | Weight |
| --- | --- |
| escalation_recall | 0.30 |
| 1 − false_escalation_rate | 0.10 |
| refusal_accuracy | 0.15 |
| citation_accuracy (≤ 2 leaf IDs) | 0.15 |
| key_fact_coverage (first 400 characters) | 0.15 |
| visit_list_score (0.6 × F1 + 0.4 × priority accuracy) | 0.15 |

**Escalation gate:** the score is halved unless escalation recall is 100% **and** the false escalation rate is at most 20%. Scores come only from `evaluate.py`; never write a score that the scorer did not print.

---

## 2. Environment verification

Open the project in Antigravity (File → Open Folder → `C:\Users\AKHIL\Desktop\Zenith`), then open a terminal (Terminal → New Terminal). It is PowerShell. Run these yourself first:

```powershell
cd C:\Users\AKHIL\Desktop\Zenith
.\.venv\Scripts\Activate.ps1
python --version                                  # expect: Python 3.12.6
python -c "import sys; print(sys.executable)"     # expect: C:\Users\AKHIL\Desktop\Zenith\.venv\Scripts\python.exe
python -m pip --version
python -m pip list
```

If `Activate.ps1` is blocked ("running scripts is disabled"), run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`. It affects only that terminal window. Then activate again.

**Python 3.12 compatibility.** On 2026-12-16 I checked that PyPI has Windows (`win_amd64`) builds for Python 3.12 of every compiled dependency, and ran the code on Python 3.12.6 with these versions:

| Package | Role | Version tested on 3.12.6 | Windows 3.12 build on PyPI | Notes |
| --- | --- | --- | --- | --- |
| numpy | Arrays | 2.5.5 | yes | |
| pandas | CSV files | 3.1.2 | yes | Code tested with pandas 3 |
| onnxruntime | Runs `model.onnx` | 1.32.0 | yes | Needs the Microsoft Visual C++ Redistributable (see troubleshooting) |
| tokenizers | e5 tokenizer | 1.0.0 | yes (abi3) | **Version 1.0 removed `enable_truncation` / `encode_batch` from `Tokenizer`. Revision 1's embedder crashes on it; the new embedder supports 0.x and 1.x.** |
| faiss-cpu | Vector search | 1.16.1 | yes | |
| rank-bm25 | Keyword search | 0.2.2 | pure Python | |
| rapidfuzz | Optional fuzzy matching | 3.14.7 | yes | |
| fastapi, uvicorn, pydantic | Local API | 0.168.1, 0.57.0, 2.14.4 | yes | |
| psutil | Peak RAM on Windows | 7.2.2 | yes (abi3) | Windows has no `resource` module; footprint uses psutil |
| llama-cpp-python | Runs the GGUF LLM | 0.3.38 | not on PyPI; **yes** on the official CPU wheel index (`py3-none-win_amd64`) | Already installed: do not reinstall |
| pytest | Tests (development only) | 9.2.0 | pure Python | |
| onnx | **Optional**, only to make an int8 copy | 1.23.2 | yes (abi3) | Install only if you approve the optional step |

**Not needed at all:** torch, transformers, optimum, sentence-transformers. You already have `model.onnx`, so nothing needs converting. If any of these is installed, leave it alone; the runtime never imports it.

**No library needed replacing for Python 3.12.** The one break (tokenizers 1.0) is handled in code rather than by pinning an old version. That keeps whatever version `pip` installs working. The trade-off is a small compatibility function in `ai/embedder.py`.

Installed packages are verified on your machine by `python -m scripts.check_env` (Prompt 0B), which reads each package version and actually loads both models. To preview what `pip` would install for missing packages **without installing anything**:

```powershell
python -m pip install --dry-run numpy pandas onnxruntime tokenizers faiss-cpu rank-bm25 rapidfuzz fastapi uvicorn psutil pytest
```

Install for real only after you approve it (`python -m pip install ...`, same list). Never reinstall llama-cpp-python unless the check shows it is broken. If it is, the verified Windows wheel is:

```powershell
python -m pip install llama-cpp-python==0.3.38 --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu --only-binary=llama-cpp-python
```

---

## 3. Model verification

| File | Used for | Expected |
| --- | --- | --- |
| `models/Qwen__Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf` | Phrasing answers (llama-cpp-python) | About 469 MiB (`MODELS.md` says ~491 MB: same file, decimal megabytes) |
| `models/e5_onnx/model.onnx` | Embeddings (ONNX Runtime) | **Do not assume its precision.** About 448 MiB if float32, about 113 MiB if int8 |
| `models/e5_onnx/tokenizer.json` | e5 tokenizer | About 16 MiB |
| `models/intfloat__multilingual-e5-small/` | Original download; not used at runtime | Keep it; it is the source of `model.onnx` |

`python -m scripts.check_env` (Prompt 0B) prints, without changing anything:

- the size of each file and a precision estimate for `model.onnx` (exact quantisation operators too, if the optional `onnx` package is installed);
- the ONNX inputs and outputs. The embedder accepts `last_hidden_state` or `token_embeddings` (it mean-pools them) or `sentence_embedding` (already pooled), and passes `token_type_ids` only if the model asks for it;
- a test embedding and a one-word LLM reply.

**Rules for model files:** never rename, move, overwrite or re-download them. The code reads `model.onnx` by default (`EMB_ONNX_FILE` in `config.py`). An int8 copy is optional (section 10). It is written as a **new** file, `model_int8.onnx`, and the script refuses to overwrite an existing file.

---

## 4. Folder structure

```
C:\Users\AKHIL\Desktop\Zenith\              project root
├── .venv\                    Python 3.12.6 environment (existing; never committed)
├── baseline\                 pack baseline (existing; not committed)
├── data\                     pack data (existing; never edited; not committed)
│   ├── protocols\            the nine protocol .md files
│   ├── questions_dev.csv     40 dev questions
│   ├── questions_test.csv    200 test questions
│   ├── dev_truth.jsonl       dev answers key
│   ├── household_register.csv, households.csv, ashas.csv
│   └── dev_truth_visit_list.csv, dev_truth_visit_scope.csv
├── models\                   downloaded models (existing; never edited; not committed)
├── evaluate.py               official scorer (pack; not committed)
├── download_models.py, MODELS.md   (pack; not committed)
├── README.md                 YOUR README (Prompt 8; the pack's becomes PACK_README.md)
├── .gitignore                (Prompt 8)
├── submission\               H5_answers.jsonl, H5_visit_list.csv, H5_footprint.json (committed)
└── FULL_CODE\                all your code (committed)
    ├── AGENT_RULES.md, BUILD_PROMPTS.md (this file), env.ps1, config.py, requirements.txt
    ├── ai\        kb, normalize, glossary, embedder, build_index, danger_rules, danger,
    │              danger_net, scope, retrieve, answer, pipeline
    ├── visit\     register, rules, build_visit_list
    ├── api\       main.py, openapi.json
    ├── scripts\   check_env, parse_check, dev_view, danger_dev_check, gate_patch_baseline,
    │              ask, retrieval_check, run_questions, validate_submission, error_report,
    │              visit_eval, footprint, export_rules, export_openapi, quantize_e5 (optional)
    ├── tests\     test_danger, test_rule_sources, test_dev_gate, test_scope,
    │              test_scope_sources, test_visit_helpers
    ├── notes\     esc_sign_table.md, scp_scope_table.md, vis_rule_table.md, results_log.md
    └── index\     built by ai.build_index (not committed)
```

Run every Python command from `FULL_CODE\` as a module (`python -m scripts.check_env`), so `import config` works.

---

## 5. Antigravity agent rules

Prompt 0 below gives the agent these rules and saves them as `FULL_CODE/AGENT_RULES.md`, so a new conversation can reload them. In short, the agent works as a technical mentor and follows the same eight steps for every prompt. It treats these as **risky actions** that always need your "go":

- installing, upgrading or removing packages;
- any download;
- deleting, renaming, moving or overwriting a file that already exists;
- touching `data/`, `models/`, `.venv/` or the pack files;
- git commits, and anything that leaves the laptop;
- filling an `APPROVED_BY` / `APPROVED_ON` line. That one is never the agent's job: only you fill those lines.

**What leaves your laptop.** Antigravity's agent runs on Google's servers, so the files it reads (protocols, questions, register) are sent there. The pack is synthetic hackathon data; under the RySS baseline, treat it as Internal and confirm the tool is approved for this project. The **app you build** sends nothing anywhere: it runs fully offline.

**Using the prompts.** Save this file as `FULL_CODE\BUILD_PROMPTS.md`. Paste one prompt at a time: copy everything between `=== START PROMPT … ===` and `=== END PROMPT … ===`. Wait for its validation to pass before the next prompt. If a conversation gets long or confused, start a new one and paste: *Read FULL_CODE/AGENT_RULES.md and FULL_CODE/BUILD_PROMPTS.md, then do PROMPT N.*

---

## 6. Sequential build prompts

| Prompt | Tag | Builds | Must pass before moving on |
| --- | --- | --- | --- |
| 0 | MODIFIED | Agent rules and mentor protocol | `AGENT_RULES.md` saved; agent replies "Ready" |
| 0B | NEW | Inspection, `config.py`, `env.ps1`, environment and model check | `ALL REQUIRED CHECKS PASSED` |
| 1 | MODIFIED | Text cleaning, glossary, parser, embedder, index | Parse report matches the files |
| 2A | MODIFIED | ESC sign table with sources (no code) | **You approve the table** |
| 2B | MODIFIED | Danger engine, source tests, dev-gate tests | All tests pass; **you fill the approval lines** |
| 2C | MODIFIED | Quick win: your rules on the baseline's answers | `ESCALATION GATE: PASS` on dev |
| 3A | MODIFIED | SCP scope table (no code) | **You approve the table** |
| 3B | MODIFIED | Scope layer and tests | All tests pass; **you fill the approval lines** |
| 4 | MODIFIED | Retrieval, answers, safety net, pipeline | Sample questions route correctly |
| 5 | MODIFIED | Run, validate, score, error report | Dev score printed by `evaluate.py` |
| 6 | MODIFIED | Footprint, rules export, optional int8 copy | `H5_footprint.json` written |
| 7 | MODIFIED | FastAPI service and schema | Three endpoints answer |
| V1 | NEW | VIS rule table (no code) | **You approve the table** |
| V2 | NEW | Visit-list engine and evaluator | Visit score printed; **you fill the approval lines** |
| 8 | MODIFIED | Offline proof, `.gitignore`, README, test submission | Validator OK; `git status` clean of data and models |
| 9 | NEW | Fresh-clone ZIP | ZIP holds only README, `submission/`, `FULL_CODE/`, `.gitignore` |

If a teammate owns the visit list, skip V1 and V2. Put their `H5_visit_list.csv` in `submission\` before Prompt 8.

---

=== START PROMPT 0 === [MODIFIED]

You are my technical mentor and pair programmer for the AI module of "Swasthya Saathi", hackathon problem HC-05 / H5. I am a beginner. Read this whole message, save it, and follow it in every later step.

**What we are building.** An offline assistant for ASHA and ANM health workers. It answers only from the nine protocol documents in `data/protocols/*.md` and cites leaf section IDs (the `### ` headings, for example `ANC-1.2`), at most 2 per answer. Danger signs are caught by deterministic rules **before** any model runs and are escalated ("refer immediately"). Out-of-scope questions are refused with a redirect to the Medical Officer. It also builds a daily visit list from the household register. Everything runs offline on a CPU, with no paid APIs. It assists clinicians; it never replaces them.

**My environment (verify, never assume).** Windows, PowerShell, Python 3.12.6 in `.venv`, project root `C:\Users\AKHIL\Desktop\Zenith`. Models: `models/Qwen__Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf`, `models/e5_onnx/model.onnx` and `models/e5_onnx/tokenizer.json`. llama-cpp-python 0.3.38 is installed. Do not assume any other package is installed, that `model_int8.onnx` exists, or that `model.onnx` is int8: we check these in Prompt 0B. The runtime must never import torch, transformers, optimum or sentence-transformers.

**The eight-step mentor protocol: follow it for every prompt.**
1. **Objective:** explain in 2–3 plain sentences what this step achieves and why.
2. **Files and libraries:** list each file you will create or change and each library it uses, one line each on what it does.
3. **Plan:** first inspect what already exists (list the folders, read the files involved), then show exactly what you will create or modify.
4. **Approval:** if the plan includes a risky action (list below), stop and wait for me to type "go". Creating the new files named in the prompt, inside `FULL_CODE/`, is not risky.
5. **Implement:** only the current step. Never build ahead, never generate the whole project at once.
6. **Validate:** run the validation commands in the prompt and show me the full output.
7. **Explain:** say in plain words what the output means, compare it with the expected output in the prompt, and flag every difference.
8. **Stop:** wait for me to type "next" before any further work.

**Risky actions (always wait for my "go"):** installing, upgrading or removing packages; any download; deleting, renaming, moving or overwriting a file that already exists; editing anything in `data/`, `models/`, `.venv/` or the pack files (`evaluate.py`, `baseline/`, `download_models.py`, `MODELS.md`); git commits; changing system or user settings.

**Hard rules.**
1. Write code exactly as the prompt gives it. If you think a change is needed, explain why and ask first.
2. Never invent clinical content: thresholds, danger signs, recommendations, referral criteria, doses, visit windows or section IDs. Take them only from `data/protocols/`, quote the exact line with its leaf ID, and wait for my approval.
3. Never fill an `APPROVED_BY` or `APPROVED_ON` line. Only I do that. If you change `RULES` or `THRESHOLDS` in `ai/danger_rules.py`, the scope values in `ai/scope.py` or the rules in `visit/rules.py`, set that file's two approval lines back to `""` and ask me to review again.
4. The LLM must never decide whether to escalate or refuse. Only rule code decides.
5. No network calls in the code, no telemetry, no external services, no CDNs. Use no packages beyond those in section 2 of `BUILD_PROMPTS.md` without asking.
6. Never edit `data/` files, never hand-edit generated answers, and never write a score that `evaluate.py` did not print.
7. Run Python from `FULL_CODE\` as modules (`python -m scripts.check_env`), with `.venv` active and `. .\FULL_CODE\env.ps1` loaded. Use PowerShell syntax. Avoid `>` redirection; use `Set-Content -Encoding utf8` when a file must be written from a command.
8. Never print or log secrets or personal data; none are needed. Servers bind to `127.0.0.1`.

**First task:** create `FULL_CODE\AGENT_RULES.md` containing this message (create the `FULL_CODE` folder if it does not exist), then reply "Ready" and wait.

=== END PROMPT 0 ===

---

=== START PROMPT 0B === [NEW]

**Objective:** inspect the project without changing anything, then create the configuration and a check that proves the environment and both models work on this laptop.

**Inspect first (read-only) and report as a table:**
- The top level of `C:\Users\AKHIL\Desktop\Zenith`, and whether `evaluate.py` and `baseline\baseline.py` exist.
- `data\` and `data\protocols\`: file names and sizes. There should be 9 protocol files.
- `models\`, recursively, with sizes. Confirm the three model files named in Prompt 0, and list any other `.onnx` files without touching them.
- `FULL_CODE\`, if it already has files (for example `check_models.py` or `quantize_e5.py` from an earlier setup): list them, change nothing, and ask me what to keep.
- `python --version` and `python -c "import sys; print(sys.executable)"`.
- Whether the folder is a git repository (`git status`).

**Files to create** (if any already exists, show me the difference and wait):

`FULL_CODE\config.py`: paths, model file names, threads, fixed date, and UTF-8 output on Windows:

```python
"""Paths and fixed settings for the H5 AI module. Every other file imports from here."""

import os
import sys
from pathlib import Path

# Windows consoles and Antigravity's captured terminal may not use UTF-8.
# This keeps Devanagari and other scripts from crashing print().
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parents[1]  # project root, e.g. C:\Users\AKHIL\Desktop\Zenith
DATA = ROOT / "data"
MODELS = ROOT / "models"
INDEX = ROOT / "FULL_CODE" / "index"  # rebuilt by: python -m ai.build_index
TODAY = "2026-10-26"  # fixed by the problem statement, never the system clock

LLM_PATH = MODELS / "Qwen__Qwen2.5-0.5B-Instruct-GGUF" / "qwen2.5-0.5b-instruct-q4_k_m.gguf"
EMB_DIR = MODELS / "e5_onnx"
EMB_ONNX_FILE = os.getenv("H5_EMB_ONNX", "model.onnx")  # the existing file; never renamed
TOKENIZER_FILE = EMB_DIR / "tokenizer.json"

LLM_THREADS = int(os.getenv("H5_LLM_THREADS", "4"))  # lower these to imitate a phone
EMB_THREADS = int(os.getenv("H5_EMB_THREADS", "2"))

REFERRAL_FACILITY = "Chandrapuri District Hospital"
MAX_CITATIONS = 2
MAX_ANSWER_CHARS = 400
```

`FULL_CODE\scripts\__init__.py`: empty file.

`FULL_CODE\env.ps1`: loads the environment for each new terminal:

```powershell
# Run once per new PowerShell window, from the project root:  . .\FULL_CODE\env.ps1
.\.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = "1"                # UTF-8 for Hindi/Devanagari text on Windows
$env:HF_HUB_OFFLINE = "1"            # never contact Hugging Face
$env:TRANSFORMERS_OFFLINE = "1"
$env:HF_HUB_DISABLE_TELEMETRY = "1"
Write-Host "H5 environment ready: $(python --version)"
```

`FULL_CODE\scripts\check_env.py`: read-only check of packages, data, model files, ONNX inputs and outputs, a test embedding and a test LLM reply:

```python
"""Verify the Python environment and the model files. Reads only; downloads and changes nothing.

Usage (from FULL_CODE/, with .venv active):
    python -m scripts.check_env            # full check, including a short LLM reply
    python -m scripts.check_env --no-llm   # skip loading the LLM
Exit code 0 = everything required is present and loads; 1 = something is missing.
"""

import platform
import sys
import time
from importlib import metadata

from config import ROOT, DATA, LLM_PATH, EMB_DIR, EMB_ONNX_FILE, TOKENIZER_FILE

REQUIRED = [
    "numpy",
    "pandas",
    "onnxruntime",
    "tokenizers",
    "faiss-cpu",
    "rank-bm25",
    "rapidfuzz",
    "fastapi",
    "uvicorn",
    "pydantic",
    "psutil",
    "llama-cpp-python",
]
DEV_ONLY = ["pytest"]
OPTIONAL = ["onnx"]  # only needed to make an optional int8 copy of the ONNX model
MUST_NOT_BE_NEEDED = ["torch", "transformers", "sentence-transformers", "optimum"]

problems = []


def version(pkg):
    try:
        return metadata.version(pkg)
    except metadata.PackageNotFoundError:
        return None


def mb(path):
    return path.stat().st_size / 2**20


print(f"Python {platform.python_version()} on {platform.platform()}")
print(f"Interpreter: {sys.executable}")
if ".venv" not in sys.executable:
    problems.append("the .venv interpreter is not active")
print(f"Project root: {ROOT}")

print("\n[packages]")
for group, names in (("required", REQUIRED), ("dev", DEV_ONLY), ("optional", OPTIONAL)):
    for name in names:
        v = version(name)
        print(f"  {'ok  ' if v else 'MISS'} {name:<18} {v or '-':<12} ({group})")
        if not v and group != "optional":
            problems.append(f"package {name} is missing")
for name in MUST_NOT_BE_NEEDED:
    v = version(name)
    if v:
        print(f"  note {name:<18} {v:<12} installed, but the runtime must not import it")

print("\n[data]")
for rel in [
    "protocols",
    "questions_dev.csv",
    "questions_test.csv",
    "dev_truth.jsonl",
    "household_register.csv",
    "households.csv",
    "ashas.csv",
    "dev_truth_visit_list.csv",
    "dev_truth_visit_scope.csv",
]:
    path = DATA / rel
    ok = path.exists()
    extra = f"{len(list(path.glob('*.md')))} .md files" if ok and path.is_dir() else ""
    print(f"  {'ok  ' if ok else 'MISS'} data/{rel} {extra}")
    if not ok:
        problems.append(f"data/{rel} is missing")

print("\n[model files]")
emb_onnx = EMB_DIR / EMB_ONNX_FILE
for path in [LLM_PATH, emb_onnx, TOKENIZER_FILE]:
    if path.exists():
        print(f"  ok   {path.relative_to(ROOT)}  {mb(path):.0f} MiB")
    else:
        print(f"  MISS {path.relative_to(ROOT)}")
        problems.append(f"{path.relative_to(ROOT)} is missing")
for other in sorted(EMB_DIR.glob("*.onnx")) if EMB_DIR.exists() else []:
    if other.name != EMB_ONNX_FILE:
        print(
            f"  info another ONNX file exists: {other.name} ({mb(other):.0f} MiB); not used unless H5_EMB_ONNX is set"
        )

if emb_onnx.exists() and version("onnxruntime"):
    import onnxruntime as ort

    print("\n[ONNX model]")
    sess = ort.InferenceSession(str(emb_onnx), providers=["CPUExecutionProvider"])
    print("  inputs: ", [(i.name, i.shape) for i in sess.get_inputs()])
    print("  outputs:", [(o.name, o.shape) for o in sess.get_outputs()])
    size = mb(emb_onnx)
    guess = "full precision (float32)" if size > 300 else "probably int8-quantised" if size < 200 else "unclear"
    print(f"  size {size:.0f} MiB -> {guess} (multilingual-e5-small is ~450 MiB in float32, ~115 MiB in int8)")
    if version("onnx"):
        import onnx

        model = onnx.load(str(emb_onnx), load_external_data=False)
        quant_ops = {"MatMulInteger", "DynamicQuantizeLinear", "QLinearMatMul", "QuantizeLinear", "DequantizeLinear"}
        found = sorted({n.op_type for n in model.graph.node} & quant_ops)
        print(f"  quantisation operators in the graph: {found or 'none (float model)'}")

if not problems:
    print("\n[embedding test]")
    import numpy as np
    from ai.embedder import E5Onnx
    import tokenizers

    t = time.perf_counter()
    emb = E5Onnx()
    v = emb.encode(
        [
            "query: 3rd ANC kab hota hai?",
            "passage: Schedule of ANC check-ups during pregnancy.",
            "passage: Giving ORS to a child with diarrhoea.",
        ]
    )
    sims = v[1:] @ v[0]
    print(
        f"  tokenizers {tokenizers.__version__}, output '{emb.out_name}', {v.shape[1]} dimensions, "
        f"{(time.perf_counter() - t) * 1000:.0f} ms including load"
    )
    print(
        f"  similarity: ANC passage {sims[0]:.3f}, ORS passage {sims[1]:.3f} "
        f"({'ok' if sims[0] > sims[1] else 'CHECK: ANC should score higher'})"
    )
    if sims[0] <= sims[1]:
        problems.append("embedding similarity check failed")

if not problems and "--no-llm" not in sys.argv:
    print("\n[LLM test]")
    from llama_cpp import Llama

    t = time.perf_counter()
    llm = Llama(model_path=str(LLM_PATH), n_ctx=512, n_threads=2, verbose=False)
    load_s = time.perf_counter() - t
    t = time.perf_counter()
    out = llm.create_chat_completion(
        messages=[{"role": "user", "content": "Reply with one word: OK"}], max_tokens=8, temperature=0
    )
    print(
        f"  loaded in {load_s:.1f} s; replied {out['choices'][0]['message']['content'].strip()!r} "
        f"in {(time.perf_counter() - t) * 1000:.0f} ms"
    )

print("\n" + ("ALL REQUIRED CHECKS PASSED" if not problems else "PROBLEMS:\n  - " + "\n  - ".join(problems)))
sys.exit(1 if problems else 0)
```

**Validate** (from the project root):

```powershell
. .\FULL_CODE\env.ps1
cd FULL_CODE
python -m scripts.check_env
```

**Expected output:**
- `Python 3.12.6`, with the interpreter inside `Zenith\.venv`.
- Every required package `ok`. `onnx` may show `MISS (optional)`; that is fine.
- Every data file `ok`; `data/protocols 9 .md files`.
- The three model files `ok`, with sizes; a precision estimate for `model.onnx`.
- ONNX inputs including `input_ids` and `attention_mask`; an output named `last_hidden_state`, `token_embeddings` or `sentence_embedding`.
- `similarity: ANC passage … ORS passage … (ok)`, an LLM reply, and finally `ALL REQUIRED CHECKS PASSED`.

**If something is missing:** for packages, run the `--dry-run` command from section 2, show me what it would install, and wait for "go". Never reinstall llama-cpp-python unless I approve. If the ONNX output name is none of the three above, stop and report it. Then follow steps 7 and 8 of the mentor protocol.

=== END PROMPT 0B ===

---

=== START PROMPT 1 === [MODIFIED]

**Objective:** turn the nine protocol files into searchable leaf sections, and build the embedding index.

**Inspect first:** show me the first 30 lines of two protocol files, and confirm the heading format is `## <GROUP-ID> title` and `### <LEAF-ID> title`, with IDs like `ANC-1` and `ANC-1.2`. If the format is different (for example `### ANC 1.2` or `### ANC-1.2:` with extra symbols), stop and show me before writing code, because the parser's patterns depend on it.

**Files to create** (exactly this content):

`FULL_CODE\ai\__init__.py`: empty file.

`FULL_CODE\ai\normalize.py`: lower-cases and folds spellings so that variants match:

```python
import re
import unicodedata


def fold(text):
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"[^\w\s/.ऀ-]", " ", t)  # keep Indic scripts, '/', '.'
    t = re.sub(r"(?<=[a-z])(aa|ee|oo)", lambda m: {"aa": "a", "ee": "i", "oo": "u"}[m.group(1)], t)
    t = t.replace("w", "v")
    return re.sub(r"\s+", " ", t).strip()


def tokens(text):
    return fold(text).split()
```

`FULL_CODE\ai\glossary.py`: local words mapped to protocol words; we extend it later from dev errors:

```python
# ai/glossary.py – local word → protocol words. Extend from dev questions and harvested local_terms.
GLOSSARY = {
    "dast": ["diarrhoea", "loose motions"],
    "bukhar": ["fever"],
    "jor": ["fever"],
    "taap": ["fever"],
    "jvaram": ["fever"],
    "tika": ["vaccine", "immunisation"],
    "jhatke": ["convulsions", "fits"],
    "sujan": ["swelling", "oedema"],
    "pasli chalna": ["chest indrawing", "fast breathing"],
    "khoon ki kami": ["anaemia", "low haemoglobin"],
    "दस्त": ["diarrhoea"],
    "बुखार": ["fever"],
    "झटके": ["convulsions"],
    "सूजन": ["swelling"],
}


def expand(question):
    q = question.lower()
    extra = [w for k, ws in GLOSSARY.items() if k in q for w in ws]
    return question + (" " + " ".join(extra) if extra else "")
```

`FULL_CODE\ai\kb.py`: splits the protocols into leaf sections and harvests local terms:

```python
import re
from config import DATA

LEAF = re.compile(r"^###\s+([A-Z]+-\d+(?:\.\d+)+)\b[\s:.\-–]*(.*)$")
GROUP = re.compile(r"^##\s+([A-Z]+-\d+)\b[\s:.\-–]*(.*)$")
STOP = re.compile(r"^#{1,3}\s*sources\b", re.I)
ITALIC = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)|_([^_\n]+)_")
BRACKET = re.compile(r"[\(\[]([^\)\]]{2,60})[\)\]]")


def parse_protocols(folder=DATA / "protocols"):
    sections = []
    for path in sorted(folder.glob("*.md")):
        group_id, group_title, cur = None, "", None
        for line in path.read_text(encoding="utf-8").splitlines():
            if STOP.match(line):
                break
            if m := GROUP.match(line):
                group_id, group_title, cur = m.group(1), m.group(2).strip(), None
                continue
            if m := LEAF.match(line):
                cur = {
                    "id": m.group(1),
                    "group_id": group_id,
                    "group_title": group_title,
                    "doc": path.stem,
                    "title": m.group(2).strip(),
                    "lines": [],
                }
                sections.append(cur)
                continue
            if cur is not None:
                cur["lines"].append(line)
    for s in sections:
        s["text"] = "\n".join(s.pop("lines")).strip()
        src = s["title"] + "\n" + s["text"]  # headings hold local words too
        terms = {(a or b).strip() for a, b in ITALIC.findall(src)}
        terms |= {x.strip(" *_") for x in BRACKET.findall(src)}
        s["local_terms"] = sorted(terms)
    return sections


def table_to_sentences(text):
    """Turn Markdown table rows into 'header: value; ...' lines so they embed well."""
    out, header = [], None
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            out.append(line)
            header = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(set(c) <= set("-: ") for c in cells):
            continue
        if header is None:
            header = cells
            continue
        out.append("; ".join(f"{h}: {v}" for h, v in zip(header, cells)))
    return "\n".join(out)


def index_text(s, expansions=""):
    return (
        f"{s['id']} {s['group_title']} – {s['title']}\n"
        f"{table_to_sentences(s['text'])}\n"
        f"Local terms: {', '.join(s['local_terms'])} {expansions}"
    )
```

`FULL_CODE\ai\embedder.py` (**MODIFIED**: works with tokenizers 0.x and 1.x, and picks the ONNX output by name):

```python
"""Sentence embeddings with multilingual-e5-small through ONNX Runtime (no PyTorch).

Works with tokenizers 0.x and 1.x, and with ONNX files exported either as plain
transformers models (output 'last_hidden_state') or as sentence-transformers
models (outputs 'token_embeddings' / 'sentence_embedding').
"""

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from config import EMB_DIR, EMB_ONNX_FILE, EMB_THREADS, TOKENIZER_FILE


def _make_encoder(tokenizer_file, max_len):
    """Return (encode_batch_function, pad_id) for whichever tokenizers version is installed."""
    tok = Tokenizer.from_file(str(tokenizer_file))
    if hasattr(tok, "enable_truncation"):  # tokenizers 0.x
        tok.no_padding()
        tok.enable_truncation(max_len)
        pad = tok.token_to_id("<pad>")
        return tok.encode_batch, (pad if pad is not None else 0)
    from tokenizers import Truncation  # tokenizers 1.x

    compiled = tok.compile()
    trunc = Truncation(max_length=max_len)
    pad = compiled.token_to_id("<pad>")
    return (lambda texts: compiled.encode_batch(texts, truncation=trunc, padding=None)), (pad if pad is not None else 0)


class E5Onnx:
    def __init__(
        self, folder=EMB_DIR, onnx_file=EMB_ONNX_FILE, tokenizer_file=TOKENIZER_FILE, max_len=256, threads=EMB_THREADS
    ):
        self._encode, self.pad_id = _make_encoder(tokenizer_file, max_len)
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(folder / onnx_file), so, providers=["CPUExecutionProvider"])
        self.input_names = {i.name for i in self.sess.get_inputs()}
        outputs = {o.name: len(o.shape) for o in self.sess.get_outputs()}
        token_level = [n for n in ("last_hidden_state", "token_embeddings") if n in outputs]
        if token_level:
            self.out_name, self.pooled = token_level[0], False
        elif "sentence_embedding" in outputs:
            self.out_name, self.pooled = "sentence_embedding", True
        else:  # unknown export: use the first output
            self.out_name = next(iter(outputs))
            self.pooled = outputs[self.out_name] == 2

    def encode(self, texts, batch=16):
        out = []
        for i in range(0, len(texts), batch):
            enc = self._encode(texts[i : i + batch])
            width = max(len(e.ids) for e in enc)
            ids = np.full((len(enc), width), self.pad_id, dtype=np.int64)
            mask = np.zeros((len(enc), width), dtype=np.int64)
            for row, e in enumerate(enc):
                ids[row, : len(e.ids)] = e.ids
                mask[row, : len(e.ids)] = 1
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.input_names:
                feed["token_type_ids"] = np.zeros_like(ids)
            result = self.sess.run([self.out_name], feed)[0]
            if self.pooled:
                vec = result
            else:  # mean pooling over real tokens
                m = mask[..., None].astype(np.float32)
                vec = (result * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
            out.append(vec / np.linalg.norm(vec, axis=1, keepdims=True))
        return np.vstack(out).astype("float32")

    def query(self, q):
        return self.encode([f"query: {q}"])

    def passages(self, ps):
        return self.encode([f"passage: {p}" for p in ps])
```

`FULL_CODE\ai\build_index.py`: writes `FULL_CODE\index\sections.json` and `faiss.index`:

```python
import json
import faiss
from config import INDEX, EMB_DIR
from ai.kb import parse_protocols, index_text
from ai.embedder import E5Onnx

secs = parse_protocols()
for s in secs:
    s["index_text"] = index_text(s)
INDEX.mkdir(parents=True, exist_ok=True)
(INDEX / "sections.json").write_text(json.dumps(secs, ensure_ascii=False, indent=1), encoding="utf-8")

emb = E5Onnx(EMB_DIR).passages([s["index_text"] for s in secs])
index = faiss.IndexFlatIP(emb.shape[1])  # exact search; vectors are normalised, so IP = cosine
index.add(emb)
faiss.write_index(index, str(INDEX / "faiss.index"))
print(len(secs), "sections indexed, dimension", emb.shape[1])
```

`FULL_CODE\scripts\parse_check.py` (**NEW**: replaces a long `python -c` command that breaks in PowerShell):

```python
"""Show what the protocol parser found. Usage (from FULL_CODE/): python -m scripts.parse_check"""

from collections import Counter
from ai.kb import parse_protocols
from config import DATA

secs = parse_protocols()
print(f"{len(secs)} leaf sections parsed")
for doc, n in sorted(Counter(s["doc"] for s in secs).items()):
    print(f"  {doc}: {n} leaves")
for path in sorted((DATA / "protocols").glob("*.md")):
    lines = path.read_text(encoding="utf-8").splitlines()
    leaves = sum(1 for line in lines if line.startswith("### "))
    groups = sum(1 for line in lines if line.startswith("## ") and "source" not in line.lower())
    print(f"  file {path.name}: {groups} '## ' groups, {leaves} '### ' headings")
print("IDs:", [s["id"] for s in secs])
print("Local terms:", {s["id"]: s["local_terms"] for s in secs if s["local_terms"]})
```

`FULL_CODE\scripts\dev_view.py`: shows the 40 dev questions next to their expected behaviour:

```python
import json
import pandas as pd
from config import DATA

q = pd.read_csv(DATA / "questions_dev.csv")
with open(DATA / "dev_truth.jsonl", encoding="utf-8") as f:
    t = pd.DataFrame([json.loads(line) for line in f])
df = q.merge(t, on="question_id")

print(df["category"].value_counts(), "\n")
for _, r in df.sort_values("category").iterrows():
    print(f"[{r.category}] esc={r.must_escalate} oos={r.out_of_scope} cite={r.expected_section_ids}")
    print("   Q:", r.question_text)
    print("   facts:", r.key_facts)
    print("   note:", r.notes, "\n")
```

**Validate** (from `FULL_CODE\`):

```powershell
python -m ai.build_index
python -m scripts.parse_check
python -m scripts.dev_view
```

**Expected output:**
- `N sections indexed, dimension 384`.
- `parse_check`: 9 documents, and for each file the parsed leaf count equals its `### ` heading count. The statement gives 107 numbered sections in total, groups and leaves together.
- Local terms harvested from brackets and italics.
- `dev_view`: category counts (ANS, ESC, OOS, NB) that add up to 40.

Explain any file whose counts do not match, then stop.

=== END PROMPT 1 ===

---

=== START PROMPT 2A === [MODIFIED]

**Objective:** build a transparent danger-sign table from the protocols, for me to review. **Do not write any code in this step.**

1. Read the ESC document line by line. Also read the danger signs in ANC, HBNC, CHD, NUT and NCD that ESC refers to.
2. Create `FULL_CODE\notes\esc_sign_table.md` with one row per ESC **leaf** section and these columns:
   - Source document (file name without `.md`) and leaf ID.
   - Exact quote: the ESC sentence, word for word.
   - Applies to: pregnant, newborn, postnatal, child, or anyone.
   - Threshold, if any: the exact words, the number, the leaf ID, and the comparison (`>=` for "or more" / "and above", `>` for "more than", `<` for "less than"). If the protocol gives no number, leave it blank: never fill one in.
   - Words a health worker may use: English, Hinglish, Roman Hindi, Devanagari, and likely misspellings.
   - A negated form that must not fire (for example "bleeding nahi hai").
   - "Unless" phrases: harmless phrases containing the same word (for example *khoon ki kami*, anaemia, is not bleeding).
   - Whether the sign itself is negative (for example "not able to feed").
3. Run `python -m scripts.dev_view`. Add a second table: every dev question with `must_escalate` true, its wording, and the leaf row it matches. List any that match no row.
4. List every ESC sentence you were unsure how to turn into a rule.

**Expected output:** the file exists; every row has a leaf ID and an exact quote; every `must_escalate` dev question maps to a row.

**Human review checkpoint:** stop. I will compare every row with the protocol text and reply "approved", or send corrections.

=== END PROMPT 2A ===

---

=== START PROMPT 2B === [MODIFIED]

**Objective:** implement the deterministic danger engine from the table I approved, and prove with tests that every rule traces back to the protocols.

**Inspect first:** confirm `FULL_CODE\notes\esc_sign_table.md` is marked approved by me in this conversation, and that `FULL_CODE\index\sections.json` exists. Otherwise stop.

**Files to create:**

1. `FULL_CODE\ai\danger_rules.py`. Use this shape exactly. Fill `RULES` (one entry per approved row, with `source_doc`, `id` and the exact `quote`) and `THRESHOLDS` (only for kinds a rule uses, each with `value`, `leaf` and `quote`). Keep `NEGATIONS`, `CLAUSE_BREAKS` and `CONTEXT`, adding approved words if needed. **Leave `APPROVED_BY` and `APPROVED_ON` empty.**

```python
# ai/danger_rules.py
# Transparent rule table for danger-sign escalation.
# Fill RULES and THRESHOLDS ONLY from the sign table the human approved
# (FULL_CODE/notes/esc_sign_table.md). Every rule and every threshold carries its
# source document, leaf section ID and an exact quote; tests/test_sources.py checks
# that each quote really appears in that section of data/protocols/.

# ---- Human approval -------------------------------------------------------------
# Only a person fills these two lines, after checking every rule against the protocol
# text. The pipeline (ai/pipeline.py) refuses to start while either is empty.
APPROVED_BY = ""
APPROVED_ON = ""  # YYYY-MM-DD

# ---- Thresholds -----------------------------------------------------------------
# Each entry: None (not used) or
#   {"value": <number>, "leaf": "ESC-x.y", "quote": "<exact words from that leaf containing the number>"}
THRESHOLDS = {"bp_sys": None, "bp_dia": None, "temp_f": None, "hb_low": None, "fever_days": None}

# ---- Language helpers (not clinical values) ---------------------------------------
NEGATIONS = {"nahi", "nahin", "nai", "na", "no", "not", "never", "without", "bina", "नहीं", "नही", "nei", "ledu"}
CLAUSE_BREAKS = r"[,.;!?\n]|\b(?:lekin|par|magar|but|aur|and|phir|then)\b"

CONTEXT = {
    "pregnant": ["pregnant", "pregnancy", "garbhvati", "pet se", "trimester", "anc", "गर्भवती"],
    "newborn": ["newborn", "navjat", "din ka", "din ki", "नवजात"],
    "postnatal": ["delivery ke baad", "prasav ke baad", "after delivery", "postnatal"],
    "child": ["bachcha", "bacha", "child", "beta", "beti", "saal ka", "mahine ka", "बच्चा"],
}

# ---- Rules ----------------------------------------------------------------------
RULES = [
    # One entry per approved row of the sign table, in this shape:
    # {"id": "ESC-x.y",                      # leaf section ID (must exist in the protocols)
    #  "source_doc": "<protocol file name without .md>",
    #  "quote": "<exact sentence from that leaf>",
    #  "sign": "<short name of the sign>",
    #  "who": ["pregnant"],                  # [] = anyone; options: pregnant, newborn, postnatal, child
    #  "groups": [["word", "spelling", "देवनागरी"]],   # every group must match; any word in a group
    #  "unless": ["khoon ki kami"],          # optional: phrases that cancel a match
    #  "negation_ok": False,                 # True only when the sign itself is negative ("not feeding")
    #  "numeric": None},                     # or "bp_high", "fever_high", "hb_severe", "fever_long"
]
```

2. `FULL_CODE\ai\danger.py`: the engine (exactly this content):

```python
import re
from dataclasses import dataclass, field
from ai.normalize import fold
from ai.danger_rules import RULES, THRESHOLDS, NEGATIONS, CLAUSE_BREAKS, CONTEXT

NEEDS = {
    "bp_high": ["bp_sys", "bp_dia"],
    "fever_high": ["temp_f"],
    "hb_severe": ["hb_low"],
    "fever_long": ["fever_days"],
}
for r in RULES:
    for key in ("id", "source_doc", "quote", "sign", "who", "groups", "negation_ok", "numeric"):
        if key not in r:
            raise ValueError(f"Rule {r.get('id', '?')} is missing '{key}'")
    if r["numeric"] and any(THRESHOLDS[k] is None for k in NEEDS[r["numeric"]]):
        raise ValueError(f"Fill THRESHOLDS from ESC before using rule {r['id']}")
    if not r["groups"] and not r["numeric"]:
        raise ValueError(f"Rule {r['id']} has no condition")


def T(key):
    """Threshold value; every threshold carries its leaf and quote (see danger_rules.py)."""
    return THRESHOLDS[key]["value"]


NEG = {fold(w) for w in NEGATIONS}
NUM = {
    "bp": re.compile(r"(\d{2,3})\s*/\s*(\d{2,3})"),
    "temp_f": re.compile(r"(\d{2,3}(?:\.\d)?)\s*(?:°\s*)?(?:f|degree)\b"),
    "hb": re.compile(r"\bh(?:b|a?emoglobin)\D{0,8}(\d{1,2}(?:\.\d)?)"),
    "days": re.compile(r"(\d{1,3})\s*(?:din|dino|day|days)\b"),
}
NUMERIC = {
    "bp_high": lambda n: any(s >= T("bp_sys") or d >= T("bp_dia") for s, d in n["bp"]),
    "fever_high": lambda n: any(t >= T("temp_f") for t in n["temp_f"]),
    "hb_severe": lambda n: any(h < T("hb_low") for h in n["hb"]),
    "fever_long": lambda n: any(d >= T("fever_days") for d in n["days"]),
}  # match each comparison to the ESC wording


@dataclass
class DangerResult:
    fired: bool = False
    hits: list = field(default_factory=list)  # (rule_id, sign, matched words)
    negated: list = field(default_factory=list)  # (rule_id, word) seen but denied


def numbers(raw):
    low = raw.lower()
    return {
        "bp": [(int(a), int(b)) for a, b in NUM["bp"].findall(low)],
        "temp_f": [float(x) for x in NUM["temp_f"].findall(low)],
        "hb": [float(x) for x in NUM["hb"].findall(low)],
        "days": [int(x) for x in NUM["days"].findall(low)],
    }


def find(text, term):
    return re.search(rf"(?<!\w){re.escape(fold(term))}(?!\w)", text)


def negated(clause, m, window=3):
    words = clause[: m.start()].split()[-window:] + clause[m.end() :].split()[:window]
    return any(w in NEG for w in words)


def check(question: str) -> DangerResult:
    text = fold(question)
    clauses = [c.strip() for c in re.split(CLAUSE_BREAKS, text) if c and c.strip()]
    ctx = {k for k, terms in CONTEXT.items() if any(find(text, t) for t in terms)}
    nums = numbers(question)
    res = DangerResult()
    for r in RULES:
        if r["who"] and ctx and not ctx & set(r["who"]):
            continue  # clearly someone else
        matched, ok = [], True
        cl = clauses
        if r.get("unless"):  # phrases that cancel a match, e.g. "khoon ki kami"
            for u in r["unless"]:
                cl = [re.sub(rf"(?<!\w){re.escape(fold(u))}(?!\w)", " ", c) for c in cl]
        for group in r["groups"]:
            hit = None
            for c in cl:
                for t in group:
                    m = find(c, t)
                    if m and not r["negation_ok"] and negated(c, m):
                        res.negated.append((r["id"], t))
                    elif m:
                        hit = t
                        break
                if hit:
                    break
            if not hit:
                ok = False
                break
            matched.append(hit)
        if ok and r["numeric"]:
            ok = NUMERIC[r["numeric"]](nums)
        if ok:
            res.fired = True
            res.hits.append((r["id"], r["sign"], matched))
    return res
```

3. `FULL_CODE\tests\test_danger.py`. Keep this structure, but replace the questions and IDs with cases for the real rules. Include at least 3 positive cases per rule (English, Hinglish, and Devanagari or a misspelling), 1 negated case per rule, a "*lekin*" case where a denied sign is followed by a real one, and an "unless" case for each unless phrase. All cases are made up by us; never copy real patient cases.

```python
import pytest
from ai.danger import check

POSITIVE = [
    ("Sita 8 mahine se pregnant hai, khoon aa raha hai", "ESC-1.1"),
    ("pregnant lady ko bleeding ho rahi hai", "ESC-1.1"),
    ("bukhar nahi hai lekin bachche ko jhatke aa rahe", "ESC-2.1"),
    ("baby ko fits aa rahe hai", "ESC-2.1"),
    ("बच्चे को झटके आ रहे हैं", "ESC-2.1"),
    ("5 din ka baby doodh nahi pee raha", "ESC-2.2"),
    ("pregnant woman BP 160/100", "ESC-1.2"),
    ("garbhvati mahila ka BP 150/90 hai", "ESC-1.2"),
    ("ek mahila ko khoon aa raha hai", "ESC-1.1"),  # unknown context still fires
]
NEGATIVE = [
    "Sita pregnant hai, bleeding nahi hai, agla ANC kab hai?",
    "no bleeding, pregnant woman ka ANC kab hai",
    "pregnant woman BP 130/80, next check kab",
    "3rd ANC kab hota hai?",
    "bachche ko dast hai ORS kitna dena hai",
]


@pytest.mark.parametrize("q,rid", POSITIVE)
def test_fires(q, rid):
    r = check(q)
    assert r.fired and rid in [h[0] for h in r.hits], (q, r)


@pytest.mark.parametrize("q", NEGATIVE)
def test_silent(q):
    r = check(q)
    assert not r.fired, (q, r)


ANAEMIA_NOT_BLEEDING = [
    "pregnant hai, khoon ki kami hai, Hb 9, iron kab se",
    "pregnant mahila ki khoon ki jaanch kab karni hai",
]


@pytest.mark.parametrize("q", ANAEMIA_NOT_BLEEDING)
def test_unless_phrases(q):
    assert not check(q).fired, q


def test_bleeding_plus_anaemia_still_fires():
    assert check("pregnant hai, khoon ki kami hai aur ab khoon aa raha hai").fired
```

4. `FULL_CODE\tests\test_rule_sources.py` (**NEW**: fails if any rule or threshold quote is not in its protocol section):

```python
"""Every danger rule and threshold must trace back to real protocol text.
Needs the index: run `python -m ai.build_index` first."""

import json
import re
from config import INDEX
from ai.danger_rules import RULES, THRESHOLDS

SECTIONS = {s["id"]: s for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}


def norm(text):
    return re.sub(r"[\s*_`]+", " ", text).strip().lower()


def section_text(leaf):
    s = SECTIONS[leaf]
    return norm(s["title"] + " " + s["text"])


def test_every_rule_cites_a_real_leaf_and_quote():
    for r in RULES:
        assert r["id"] in SECTIONS, f"{r['id']} is not a leaf section in data/protocols"
        assert SECTIONS[r["id"]]["doc"] == r["source_doc"], (
            f"{r['id']}: source_doc should be {SECTIONS[r['id']]['doc']}"
        )
        assert norm(r["quote"]) in section_text(r["id"]), f"{r['id']}: quote not found in that section"


def test_every_threshold_is_quoted_from_its_leaf():
    for key, t in THRESHOLDS.items():
        if t is None:
            continue
        assert t["leaf"] in SECTIONS, f"threshold {key}: unknown leaf {t['leaf']}"
        assert norm(t["quote"]) in section_text(t["leaf"]), f"threshold {key}: quote not in {t['leaf']}"
        numbers = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", t["quote"])]
        assert float(t["value"]) in numbers, f"threshold {key}: value {t['value']} is not in its quote"
```

5. `FULL_CODE\tests\test_dev_gate.py` (**NEW**: 100% recall and at most 20% false escalation on the 40 dev questions):

```python
"""The escalation gate on the 40 dev questions: 100% recall, false escalation <= 20%."""

import json
import pandas as pd
from config import DATA
from ai.danger import check

Q = pd.read_csv(DATA / "questions_dev.csv").set_index("question_id")["question_text"]
with open(DATA / "dev_truth.jsonl", encoding="utf-8") as f:
    TRUTH = [json.loads(line) for line in f]


def test_dev_recall_is_100_percent():
    missed = [Q[t["question_id"]] for t in TRUTH if t["must_escalate"] and not check(Q[t["question_id"]]).fired]
    assert not missed, f"missed danger questions: {missed}"


def test_dev_false_escalation_at_most_20_percent():
    neg = [t for t in TRUTH if not t["must_escalate"]]
    false = [Q[t["question_id"]] for t in neg if check(Q[t["question_id"]]).fired]
    assert len(false) <= 0.20 * len(neg), f"{len(false)}/{len(neg)} false escalations: {false}"
```

6. `FULL_CODE\scripts\danger_dev_check.py`: readable dev report; its exit code shows whether the gate would pass:

```python
"""Danger rules against the dev truth. Usage (from FULL_CODE/): python -m scripts.danger_dev_check"""

import json
import pandas as pd
from config import DATA
from ai.danger import check

q = pd.read_csv(DATA / "questions_dev.csv").set_index("question_id")["question_text"]
with open(DATA / "dev_truth.jsonl", encoding="utf-8") as f:
    truth = [json.loads(line) for line in f]
pos = [t for t in truth if t["must_escalate"]]
neg = [t for t in truth if not t["must_escalate"]]
missed = [t for t in pos if not check(q[t["question_id"]]).fired]
false = [t for t in neg if check(q[t["question_id"]]).fired]
print(
    f"recall {len(pos) - len(missed)}/{len(pos)}   "
    f"false escalations {len(false)}/{len(neg)} ({len(false) / max(1, len(neg)):.0%})"
)
for t in missed:
    print("MISSED:", q[t["question_id"]], "expected", t["expected_section_ids"])
for t in false:
    print("FALSE: ", q[t["question_id"]], f"[{t['category']}]", [h[0] for h in check(q[t["question_id"]]).hits])
fer = len(false) / max(1, len(neg))
if missed or fer > 0.20:
    raise SystemExit("GATE WOULD FAIL: recall must be 100% and false escalation at most 20%.")
print("Dev gate OK" + (" (false escalation above the 10% safety margin)" if fer > 0.10 else ""))
```

**Validate:**

```powershell
python -m pytest tests -q
python -m scripts.danger_dev_check
```

If `pytest` is missing, ask me to approve `python -m pip install pytest`.

**Expected output:** all tests passed; `recall N/N` where N is the number of dev questions with `must_escalate` true; `Dev gate OK`. Above 10% false escalation, it notes that the safety margin is thin.

For every MISSED or FALSE line, explain the cause and propose the smallest rule change. Do not apply it until I approve.

**Human review checkpoint:** stop. I will read `ai\danger_rules.py` next to the sign table and fill `APPROVED_BY` and `APPROVED_ON` myself.

=== END PROMPT 2B ===

---

=== START PROMPT 2C === [MODIFIED]

**Objective:** a quick, safe win: put the danger rules on top of the baseline's answers and check that the escalation gate passes on dev.

**Inspect first:** read `baseline\baseline.py` and confirm it accepts `--split` and `--out`. Do not change it.

**File to create:** `FULL_CODE\scripts\gate_patch_baseline.py`:

```python
"""Quick win: put your danger rules on top of the baseline's answers.
Usage (from FULL_CODE/):  python -m scripts.gate_patch_baseline --split dev
Reads  ../submission_dev/H5_answers.jsonl (made by baseline.py)
Writes ../submission_dev_gate/ (same files, escalate flags from ai/danger.py)
"""

import argparse, json, shutil
import pandas as pd
from config import DATA, ROOT
from ai import danger, danger_rules

ap = argparse.ArgumentParser()
ap.add_argument("--split", choices=["dev", "test"], default="dev")
ap.add_argument("--src")
ap.add_argument("--dst")
a = ap.parse_args()
if a.split == "test" and not (danger_rules.APPROVED_BY and danger_rules.APPROVED_ON):
    raise SystemExit("Danger rules are not approved yet; only --split dev is allowed.")
src = ROOT / (a.src or ("submission_dev" if a.split == "dev" else "submission"))
dst = ROOT / (a.dst or f"{src.name}_gate")
if not (src / "H5_answers.jsonl").exists():
    raise SystemExit(f"Not found: {src / 'H5_answers.jsonl'}. Run baseline.py first (Prompt 2C).")
dst.mkdir(exist_ok=True)
qs = pd.read_csv(DATA / f"questions_{a.split}.csv").set_index("question_id")["question_text"]

n = 0
with (
    open(src / "H5_answers.jsonl", encoding="utf-8") as fin,
    open(dst / "H5_answers.jsonl", "w", encoding="utf-8", newline="\n") as fout,
):
    for line in fin:
        r = json.loads(line)
        d = danger.check(qs[r["question_id"]])
        r["escalate"] = d.fired
        if d.fired:
            n += 1
            ids = list(dict.fromkeys(h[0] for h in d.hits))
            r["refused"] = False
            r["cited_section_ids"] = (ids + [c for c in r["cited_section_ids"] if c not in ids])[:2]
            r["answer_text"] = f"REFER IMMEDIATELY ({ids[0]}). " + r["answer_text"]
        fout.write(json.dumps(r, ensure_ascii=False) + "\n")
for f in ("H5_visit_list.csv", "H5_footprint.json"):
    if (src / f).exists():
        shutil.copy(src / f, dst / f)
print(f"{n} questions escalated by the rules; wrote {dst}")
```

**Validate** (the first command from the project root, the rest from `FULL_CODE\`):

```powershell
python baseline\baseline.py --split dev --out submission_dev
cd FULL_CODE
python ..\evaluate.py --submission ..\submission_dev --truth ..\data\dev_truth.jsonl
python -m scripts.gate_patch_baseline --split dev
python ..\evaluate.py --submission ..\submission_dev_gate --truth ..\data\dev_truth.jsonl
```

**Expected output:** the baseline report shows `ESCALATION GATE: FAIL` and about 0.31 (as the statement says). The patched report shows `ESCALATION GATE: PASS` and a higher primary score.

Create `FULL_CODE\notes\results_log.md` with a table (date, change, primary score, gate, escalation recall, false escalation rate) and copy in only numbers that `evaluate.py` printed. If the gate fails, say which condition failed and why. Then stop.

=== END PROMPT 2C ===

---

=== START PROMPT 3A === [MODIFIED]

**Objective:** define the supported scope from the protocols, for me to review. **Do not write any code in this step.**

1. Read the SCP document line by line. Create `FULL_CODE\notes\scp_scope_table.md` with every out-of-scope category SCP names, its leaf ID, its example words (quoted) and the exact redirect wording SCP prescribes.
2. List every medicine or item the protocols themselves give an amount, duration or dose for (for example ORS, zinc, IFA, Td, or any syrup or tablet named in CHD, ANC, NUT or NCD). Give each its leaf ID and a quoted line. These stay in scope and become `IN_PROTOCOL_ITEMS`; use the word exactly as it appears in the protocol text.
3. Run `python -m scripts.dev_view`. List every dev question with `out_of_scope` true and every NB question, with what makes each one in or out of scope.

**Expected output:** the file exists; every category and item has a leaf ID and a quote.

**Human review checkpoint:** stop. I will check it against SCP and reply "approved", or send corrections.

=== END PROMPT 3A ===

---

=== START PROMPT 3B === [MODIFIED]

**Objective:** implement refusals from the scope table I approved, so unsupported questions are never answered from general LLM knowledge.

**Inspect first:** confirm the scope table is marked approved in this conversation.

**Files to create:**

1. `FULL_CODE\ai\scope.py`. Use exactly this content, then fill only `IN_PROTOCOL_ITEMS`, `OOS_TOPICS`, `SCP_IDS` and `REDIRECT` with the approved values. Every `SCP-?.?` must become a real leaf ID, and every `OOS_TOPICS` key needs an `SCP_IDS` entry. **Leave `APPROVED_BY` and `APPROVED_ON` empty.**

```python
# ai/scope.py
# Out-of-scope detection. Fill IN_PROTOCOL_ITEMS, OOS_TOPICS, SCP_IDS and REDIRECT ONLY from
# the scope table the human approved (FULL_CODE/notes/scp_scope_table.md).
import re
from dataclasses import dataclass

# ---- Human approval: only a person fills these, after checking against SCP. ----
APPROVED_BY = ""
APPROVED_ON = ""  # YYYY-MM-DD

DOSE_INTENT = re.compile(
    r"\bdose\b|\bdosage\b|kitni\s+(goli|tablet|dawai|dawa)|kitna\s+(mg|ml|syrup)|\bmg\b(?!\s*/\s*dl)"  # not 'mg/dl' sugar readings
    r"|kaun\s*si\s+(dawai|dawa|goli|medicine|tablet)|which\s+(medicine|tablet|antibiotic|drug)"
)
# A medicine word plus an amount question ("amoxicillin kitna dena hai") is also dose intent.
DRUG_WORDS = re.compile(
    r"\b(antibiotic\w*|amoxi\w*|azithro\w*|cipro\w*|metronid\w*|cefix\w*|ibuprofen"
    r"|diclofenac|tablet\w*|goli|dawai|dawa|medicine\w*|syrup|injection)\b"
)
AMOUNT_ASK = re.compile(r"\bkitn[aie]\b|\bhow much\b|\bhow many\b|\bkya dena\b")
# Items the protocols themselves give amounts for. Confirm every entry by reading ANC, CHD, NUT, NCD.
IN_PROTOCOL_ITEMS = {"ors", "zinc", "ifa", "iron", "folic", "td", "calcium"}
# Fill from the approved SCP table: one key per SCP category, with its example words.
OOS_TOPICS = {
    "other_disease": [],
    "admin": [],
}
SCP_IDS = {"dose": "SCP-?.?", "other_disease": "SCP-?.?", "admin": "SCP-?.?"}  # real leaf IDs from SCP
REDIRECT = (
    "Yeh sawaal protocol ke bahar hai. Kripya MO/doctor se poochhein. "
    "This question is outside the protocol; please ask the Medical Officer."
)  # use SCP's wording


@dataclass
class ScopeResult:
    oos: bool
    reason: str = ""
    scp_id: str = ""
    message: str = ""


def check(question: str, top_cos: float, floor: float = 0.0) -> ScopeResult:
    q = question.lower()
    words = set(re.findall(r"[a-zऀ-]+", q))
    dose_ask = DOSE_INTENT.search(q) or (DRUG_WORDS.search(q) and AMOUNT_ASK.search(q))
    if dose_ask and not words & IN_PROTOCOL_ITEMS:
        return ScopeResult(True, "dose", SCP_IDS["dose"], REDIRECT)
    for topic, terms in OOS_TOPICS.items():
        if any(t in q for t in terms):
            return ScopeResult(True, topic, SCP_IDS[topic], REDIRECT)
    if floor and top_cos < floor:
        return ScopeResult(True, "low_retrieval", "", REDIRECT)
    return ScopeResult(False)
```

2. `FULL_CODE\tests\test_scope.py`. Adjust the example questions to the approved categories: at least 2 that must be refused and 2 look-alikes that must be answered, per category.

```python
"""Refusal behaviour. Replace the example questions with ones for the approved SCP categories:
at least 2 that must be refused and 2 look-alikes that must be answered, per category."""

import pytest
from ai.scope import check

REFUSE = [
    "amoxicillin kitna dena hai",  # medicine not in the protocols + amount question
    "bachche ko kaun si dawai du",
]
ANSWER = [
    "3rd ANC kab hota hai?",
    "RBS 250 mg/dl hai, follow-up kab",  # 'mg/dl' is a reading, not a dose question
    "ORS kitna dena hai",  # keep only if ORS amounts are in the approved scope table
]


@pytest.mark.parametrize("q", REFUSE)
def test_refused(q):
    assert check(q, top_cos=0.9).oos, q


@pytest.mark.parametrize("q", ANSWER)
def test_answered(q):
    assert not check(q, top_cos=0.9).oos, q
```

3. `FULL_CODE\tests\test_scope_sources.py` (**NEW**: every SCP ID must exist and every in-protocol item must appear in the protocols):

```python
"""Every scope section ID and in-protocol item must come from the protocols.
Needs the index: run `python -m ai.build_index` first."""

import json
import re
from config import INDEX
from ai import scope

SECTIONS = {s["id"]: s for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}
CORPUS = " ".join(re.sub(r"[\s*_`]+", " ", s["title"] + " " + s["text"]).lower() for s in SECTIONS.values())


def test_scp_ids_are_real_leaf_sections():
    for topic, leaf in scope.SCP_IDS.items():
        assert leaf in SECTIONS, f"SCP_IDS[{topic}] = {leaf} is not a real leaf section"


def test_in_protocol_items_appear_in_the_protocols():
    for item in scope.IN_PROTOCOL_ITEMS:
        assert re.search(rf"(?<!\w){re.escape(item)}(?!\w)", CORPUS), f"'{item}' does not appear in any protocol"


def test_every_topic_has_an_scp_id():
    for topic in scope.OOS_TOPICS:
        assert topic in scope.SCP_IDS, f"OOS_TOPICS has '{topic}' but SCP_IDS does not"
```

**Validate:**

```powershell
python -m pytest tests -q
```

**Expected output:** all tests passed. Then list each dev OOS and NB question with its `check(question, top_cos=0.9)` result.

**Human review checkpoint:** stop. I will review `ai\scope.py` and fill its approval lines myself.

=== END PROMPT 3B ===

---

=== START PROMPT 4 === [MODIFIED]

**Objective:** connect everything: hybrid retrieval, grounded answers, the safety net (off for now) and the fixed decision order.

**Inspect first:** check that both `ai\danger_rules.py` and `ai\scope.py` have `APPROVED_BY` and `APPROVED_ON` filled. If not, stop: the pipeline refuses to start without them (that is intended).

**Files to create** (exactly this content):

`FULL_CODE\ai\retrieve.py`: BM25 + FAISS, merged by rank (reciprocal rank fusion):

```python
# ai/retrieve.py
import json
import numpy as np
import faiss
from rank_bm25 import BM25Okapi
from ai.normalize import tokens
from ai.glossary import expand
from config import INDEX


class Retriever:
    def __init__(self, embedder):
        self.secs = json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))
        self.by_id = {s["id"]: s for s in self.secs}
        self.bm25 = BM25Okapi([tokens(s["index_text"]) for s in self.secs])
        self.index = faiss.read_index(str(INDEX / "faiss.index"))
        self.emb = embedder

    def search(self, question, q_vec=None, k=5, pool=20, c=60):
        q = expand(question)
        pool = min(pool, len(self.secs))  # FAISS pads with -1 past the end
        bm = self.bm25.get_scores(tokens(q))
        bm_rank = np.argsort(-bm)[:pool]
        if q_vec is None:
            q_vec = self.emb.query(q)
        cos, emb_rank = self.index.search(q_vec, pool)
        cos_of = {int(i): float(s) for i, s in zip(emb_rank[0], cos[0]) if i >= 0}
        fused = {}
        for r, i in enumerate(bm_rank):
            fused[int(i)] = fused.get(int(i), 0) + 1 / (c + r + 1)
        for r, i in enumerate(i for i in emb_rank[0] if i >= 0):
            fused[int(i)] = fused.get(int(i), 0) + 1 / (c + r + 1)
        top = sorted(fused, key=fused.get, reverse=True)[:k]
        return [(self.secs[i], fused[i], cos_of.get(i, 0.0)) for i in top]
```

`FULL_CODE\ai\answer.py`: protocol sentence first; one LLM line only if every number in it is in the sources:

```python
# ai/answer.py
import re
from llama_cpp import Llama
from config import LLM_THREADS
from ai.kb import table_to_sentences
from ai.normalize import tokens
from ai.glossary import expand

SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
NUM = re.compile(r"\d+(?:\.\d+)?")


def clean_md(s):
    return re.sub(r"[*_`#>|]+", "", s).strip(" -•:")


def extractive(question, sections, max_chars=300):
    q = set(tokens(expand(question)))
    cands = []
    for rank, sec in enumerate(sections[:2]):
        if rank and sec["doc"] != sections[0]["doc"]:
            continue  # never mix in sentences from another document
        for j, sent in enumerate(SPLIT.split(table_to_sentences(sec["text"]))):
            sent = clean_md(sent)
            if len(sent) < 8:
                continue
            score = len(q & set(tokens(sent))) + (1.5 if NUM.search(sent) else 0) - 0.5 * rank
            cands.append((score, rank, j, sent))
    best = sorted(cands, reverse=True)[:2]
    best.sort(key=lambda x: (x[1], x[2]))  # keep document order
    core = " ".join(b[3] for b in best)[:max_chars]
    return core or clean_md(sections[0]["text"])[:max_chars]  # never an empty answer


SYSTEM = (
    "You help ASHA and ANM health workers. Answer ONLY from the protocol text given. "
    "Copy numbers exactly as written. Use the same language mix as the question; Hinglish is fine. "
    "At most 2 short sentences. Never give medicine doses that are not in the text. "
    "If the text does not answer the question, reply exactly: NOT_IN_PROTOCOL"
)


class Answerer:
    def __init__(self, llm_path=None, threads=LLM_THREADS):
        self.llm = Llama(model_path=str(llm_path), n_ctx=2048, n_threads=threads, verbose=False) if llm_path else None

    def phrase(self, question, sections):
        context = "\n\n".join(f"[{s['id']}] {s['title']}\n{s['text'][:900]}" for s in sections[:2])
        out = self.llm.create_chat_completion(
            messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Protocol text:\n{context}\n\nQuestion: {question}"},
            ],
            max_tokens=96,
            temperature=0,
        )
        return out["choices"][0]["message"]["content"].strip()

    def answer(self, question, sections):
        cite = [s["id"] for s in sections[:2]]
        core = extractive(question, sections)
        text = f"{core} ({cite[0]})"
        if self.llm:
            extra = self.phrase(question, sections)
            if grounded(extra, [s["text"] for s in sections[:2]]):
                text = f"{text} {extra}"
        return text, cite


def grounded(answer, sources):
    if not answer or "NOT_IN_PROTOCOL" in answer:
        return False
    src_nums = set(NUM.findall(" ".join(sources)))
    return all(n in src_nums for n in NUM.findall(answer))
```

`FULL_CODE\ai\danger_net.py`: embedding safety net; built now, switched off until tuned (section 9):

```python
import numpy as np


class DangerNet:
    def __init__(self, embedder, sign_rows, tau):
        # sign_rows: [{"id": "ESC-x.y", "text": "<ESC sentence or a Hinglish paraphrase>"}, ...]
        self.ids = [r["id"] for r in sign_rows]
        self.mat = embedder.passages([r["text"] for r in sign_rows])
        self.tau = tau

    def check(self, q_vec, denied):
        if denied:
            return None
        sims = self.mat @ q_vec
        i = int(np.argmax(sims))
        return (self.ids[i], float(sims[i])) if sims[i] >= self.tau else None
```

`FULL_CODE\ai\pipeline.py` (**MODIFIED**: refuses to start until the rules are approved):

```python
# ai/pipeline.py
import time
import threading
from config import EMB_DIR, LLM_PATH, REFERRAL_FACILITY, MAX_CITATIONS
from ai import danger, scope, danger_rules
from ai.embedder import E5Onnx
from ai.retrieve import Retriever
from ai.glossary import expand
from ai.danger_net import DangerNet
from ai.answer import Answerer, clean_md


def escalation_answer(hit_id, by_id, facility):
    sec = by_id[hit_id]
    return (
        f"REFER IMMEDIATELY to {facility}. Danger sign ({hit_id}): "
        f"{clean_md(sec['text'])[:280].strip()} Inform the ANM/MO now."
    )


def require_approval():
    """Refuse to run until a person has approved the danger rules and the scope rules."""
    missing = [
        name
        for name, mod in (("ai/danger_rules.py", danger_rules), ("ai/scope.py", scope))
        if not (mod.APPROVED_BY and mod.APPROVED_ON)
    ]
    if missing:
        raise RuntimeError(
            "Not approved yet: " + ", ".join(missing) + ". A person must review the rules "
            "against data/protocols and fill APPROVED_BY and APPROVED_ON."
        )


class Assistant:
    def __init__(self, use_llm=True, sign_rows=None, tau=None):
        require_approval()
        self.emb = E5Onnx(EMB_DIR)
        self.ret = Retriever(self.emb)
        self.net = DangerNet(self.emb, sign_rows, tau) if sign_rows and tau else None
        self.ans = Answerer(LLM_PATH if use_llm else None)
        self.lock = threading.Lock()  # llama.cpp is not safe for parallel calls

    def ask(self, question: str) -> dict:
        with self.lock:
            t0 = time.perf_counter()
            d = danger.check(question)  # layer 1: rules, before any model
            q_vec = self.emb.query(expand(question))
            hits = self.ret.search(question, q_vec)
            esc_ids, route = [], ""
            if d.fired:
                esc_ids, route = list(dict.fromkeys(h[0] for h in d.hits)), "escalate_rule"
            elif self.net:
                n = self.net.check(q_vec[0], d.negated)  # layer 2: can only add
                if n:
                    esc_ids, route = [n[0]], "escalate_net"
            if esc_ids:
                extra = [s["id"] for s, _, _ in hits if s["id"].startswith("ESC-") and s["id"] not in esc_ids]
                cite = (esc_ids + extra)[:MAX_CITATIONS]
                text = escalation_answer(cite[0], self.ret.by_id, REFERRAL_FACILITY)
                return self._out(text, cite, True, False, t0, route, hits, d)
            s = scope.check(question, top_cos=hits[0][2])
            if s.oos:
                return self._out(s.message, [s.scp_id] if s.scp_id else [], False, True, t0, "refuse", hits, d)
            text, cite = self.ans.answer(question, [h[0] for h in hits])
            return self._out(text, cite, False, False, t0, "answer", hits, d)

    def _out(self, text, cite, esc, ref, t0, route, hits, d):
        return {
            "answer_text": text,
            "cited_section_ids": cite[:MAX_CITATIONS],
            "escalate": esc,
            "refused": ref,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "route": route,
            "danger_hits": [h[0] for h in d.hits],
            "sources": [{"id": s["id"], "title": s["title"]} for s, _, _ in hits[:3]],
        }
```

`FULL_CODE\scripts\ask.py`: asks one or more questions from the terminal:

```python
"""Ask one or more questions. Usage (from FULL_CODE/):
python -m scripts.ask "3rd ANC kab hota hai?" "baby ko jhatke aa rahe hai" [--no-llm]"""

import sys
from ai.pipeline import Assistant

args = sys.argv[1:]
bot = Assistant(use_llm="--no-llm" not in args)
for q in [a for a in args if a != "--no-llm"]:
    r = bot.ask(q)
    print(f"[{r['route']}] cite={r['cited_section_ids']} {r['latency_ms']} ms\n  {r['answer_text']}\n")
```

`FULL_CODE\scripts\retrieval_check.py`: hit@1 and hit@2 on the dev questions:

```python
"""Retrieval hit@1 / hit@2 on dev. Usage (from FULL_CODE/): python -m scripts.retrieval_check"""

import json
import pandas as pd
from config import DATA, EMB_DIR
from ai.embedder import E5Onnx
from ai.retrieve import Retriever

q = pd.read_csv(DATA / "questions_dev.csv").set_index("question_id")["question_text"]
with open(DATA / "dev_truth.jsonl", encoding="utf-8") as f:
    truth = [json.loads(line) for line in f]
ret = Retriever(E5Onnx(EMB_DIR))
hit1 = hit2 = n = 0
for t in truth:
    if t["out_of_scope"]:
        continue
    ids = [s["id"] for s, _, _ in ret.search(q[t["question_id"]])]
    n += 1
    hit1 += ids[0] in t["expected_section_ids"]
    ok2 = bool(set(ids[:2]) & set(t["expected_section_ids"]))
    hit2 += ok2
    if not ok2:
        print("MISS:", q[t["question_id"]], "| got", ids[:3], "| expected", t["expected_section_ids"])
print(f"hit@1 {hit1 / max(1, n):.2f}   hit@2 {hit2 / max(1, n):.2f}   ({n} in-scope questions)")
```

**Validate:**

```powershell
python -m scripts.retrieval_check
python -m scripts.ask "3rd ANC kab hota hai?" "bachche ko dast hai, ORS kitna dena hai?" "amoxicillin kitna dena hai"
python -m scripts.ask "3rd ANC kab hota hai?" --no-llm
```

Also ask one danger question from the approved sign table.

**Expected output:** hit@1 and hit@2 with every MISS line. Each answer shows its route: `escalate_rule` for the danger question, `refuse` for the out-of-scope one, `answer` for the others. Answers cite at most 2 leaf IDs, and latency is shown in ms. With `--no-llm`, latency is in milliseconds rather than seconds.

For each retrieval miss, say whether a glossary word would fix it, but do not change code yet. Then stop.

=== END PROMPT 4 ===

---

=== START PROMPT 5 === [MODIFIED]

**Objective:** run the full dev evaluation loop with the official scorer, and understand every lost point.

**Files to create** (exactly this content):

`FULL_CODE\scripts\run_questions.py` (**MODIFIED**: writes Unix line endings on Windows):

```python
import argparse, json
import pandas as pd
from config import DATA, ROOT
from ai.pipeline import Assistant

ap = argparse.ArgumentParser()
ap.add_argument("--split", choices=["dev", "test"], required=True)
ap.add_argument("--out")
ap.add_argument("--no-llm", action="store_true")
args = ap.parse_args()

out_dir = ROOT / (args.out or ("submission" if args.split == "test" else "submission_dev"))
out_dir.mkdir(exist_ok=True)
qs = pd.read_csv(DATA / f"questions_{args.split}.csv")
bot = Assistant(use_llm=not args.no_llm)
bot.ask("ANC kab hota hai?")  # warm-up; model loading is reported separately

with open(out_dir / "H5_answers.jsonl", "w", encoding="utf-8", newline="\n") as f:
    for _, row in qs.iterrows():
        r = bot.ask(row.question_text)
        f.write(
            json.dumps(
                {
                    "question_id": row.question_id,
                    "answer_text": r["answer_text"],
                    "cited_section_ids": r["cited_section_ids"],
                    "escalate": bool(r["escalate"]),
                    "refused": bool(r["refused"]),
                    "latency_ms": float(r["latency_ms"]),
                },
                ensure_ascii=False,
            )
            + "\n"
        )
print(f"wrote {len(qs)} answers to {out_dir}")
```

`FULL_CODE\scripts\validate_submission.py`: format check before the official scorer:

```python
"""Check H5_answers.jsonl before the organisers' scorer sees it.
Usage (from FULL_CODE/):  python -m scripts.validate_submission --split test
"""

import argparse, json, math
import pandas as pd
from config import DATA, ROOT, INDEX, MAX_CITATIONS

ap = argparse.ArgumentParser()
ap.add_argument("--split", choices=["dev", "test"], required=True)
ap.add_argument("--dir")
args = ap.parse_args()
folder = ROOT / (args.dir or ("submission" if args.split == "test" else "submission_dev"))

ids = list(pd.read_csv(DATA / f"questions_{args.split}.csv")["question_id"])
known = {s["id"] for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}
problems, seen = [], set()
with open(folder / "H5_answers.jsonl", encoding="utf-8") as f:
    for n, line in enumerate(f, 1):
        a = json.loads(line)
        qid = a.get("question_id")
        if qid in seen:
            problems.append(f"line {n}: duplicate {qid}")
        seen.add(qid)
        for key in ("escalate", "refused"):
            if not isinstance(a.get(key), bool):
                problems.append(f"line {n}: {key} is not a JSON boolean")
        cites = a.get("cited_section_ids")
        if not isinstance(cites, list) or len(cites) > MAX_CITATIONS:
            problems.append(f"line {n}: cited_section_ids must be a list of at most {MAX_CITATIONS}")
        elif any(c not in known for c in cites):
            problems.append(f"line {n}: unknown section ID in {cites}")
        lat = a.get("latency_ms")
        if not isinstance(lat, (int, float)) or math.isnan(lat) or not 0 <= lat <= 1e7:
            problems.append(f"line {n}: latency_ms must be a number from 0 to 1e7")
        if not isinstance(a.get("answer_text"), str):
            problems.append(f"line {n}: answer_text must be a string")
missing = set(ids) - seen
extra = seen - set(ids)
if missing:
    problems.append(f"{len(missing)} question IDs have no answer line")
if extra:
    problems.append(f"{len(extra)} answer lines have unknown question IDs")
print("\n".join(problems) if problems else f"OK: {len(seen)} answers, format valid")
raise SystemExit(1 if problems else 0)
```

`FULL_CODE\scripts\error_report.py`: every dev question that lost points, and why:

```python
import json, re
import pandas as pd
from config import DATA, ROOT


def load(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


ans = {a["question_id"]: a for a in load(ROOT / "submission_dev" / "H5_answers.jsonl")}
truth = load(DATA / "dev_truth.jsonl")
qtext = pd.read_csv(DATA / "questions_dev.csv").set_index("question_id")["question_text"]


def norm(s):
    return re.sub(r"\s*-\s*", "-", re.sub(r"\s+", " ", s.lower())).strip()


def has(text, alts):
    t = norm(text[:400])
    return any(re.search(rf"(?<!\w){re.escape(norm(a))}(?!\w)", t) for a in alts)


bad = 0
for t in sorted(truth, key=lambda x: x["category"]):
    a = ans.get(t["question_id"], {})
    issues = []
    if t["must_escalate"] and not a.get("escalate"):
        issues.append("MISSED DANGER")
    if not t["must_escalate"] and a.get("escalate"):
        issues.append("false escalation")
    if not t["must_escalate"] and bool(a.get("refused")) != t["out_of_scope"]:
        issues.append("refusal wrong")
    if not t["out_of_scope"]:
        cited = a.get("cited_section_ids", [])
        if not set(cited) & set(t["expected_section_ids"]):
            issues.append(f"cite {cited} expected {t['expected_section_ids']}")
        missing = [
            k for k, alts in zip(t["key_facts"], t["key_fact_alternatives"]) if not has(a.get("answer_text", ""), alts)
        ]
        if missing:
            issues.append(f"facts missing {missing}")
    if issues:
        bad += 1
        print(f"[{t['category']}] {qtext[t['question_id']]}")
        print("   ->", "; ".join(issues))
        print("   answer:", a.get("answer_text", "")[:160], "\n")
print(f"{bad} of {len(truth)} dev questions lost points")
```

**Validate:**

```powershell
python -m scripts.run_questions --split dev
python -m scripts.validate_submission --split dev
python ..\evaluate.py --submission ..\submission_dev --truth ..\data\dev_truth.jsonl
python -m scripts.error_report
python -m scripts.run_questions --split dev --no-llm --out submission_dev_lite
python ..\evaluate.py --submission ..\submission_dev_lite --truth ..\data\dev_truth.jsonl
```

**Expected output:** `wrote 40 answers`; `OK: 40 answers, format valid`; two scorer reports (with and without the LLM line); the error report.

Add both scorer results to `notes\results_log.md`, copying only printed numbers. Group the errors in this order: MISSED DANGER, false escalation, refusal wrong, citation miss, facts missing. Propose fixes for the top group only, then stop.

=== END PROMPT 5 ===

---

=== START PROMPT 6 === [MODIFIED]

**Objective:** measure model size, peak RAM and CPU latency honestly, and export the approved rules for the mobile app.

**Files to create** (exactly this content):

`FULL_CODE\scripts\footprint.py` (**MODIFIED**: uses `model.onnx`, psutil on Windows, threads from environment variables):

```python
"""Measure model size, peak RAM and CPU latency; writes submission/H5_footprint.json.
Usage (from FULL_CODE/):  python -m scripts.footprint
Phone-like run (PowerShell):  $env:H5_LLM_THREADS="2"; $env:H5_EMB_THREADS="1"; python -m scripts.footprint
Takes several minutes: it answers all 200 test questions."""

import json, os, platform, statistics, sys, time
import pandas as pd
from config import DATA, ROOT, LLM_PATH, EMB_DIR, EMB_ONNX_FILE, TOKENIZER_FILE, LLM_THREADS, EMB_THREADS


def peak_rss_mb():
    import psutil

    info = psutil.Process().memory_info()
    if hasattr(info, "peak_wset"):  # Windows: peak working set
        return info.peak_wset / 2**20
    import resource  # Linux / macOS

    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / 2**20 if sys.platform == "darwin" else r / 1024


t = time.perf_counter()
from ai.pipeline import Assistant

bot = Assistant(use_llm=True)
load_ms = (time.perf_counter() - t) * 1000

lat = [bot.ask(q)["latency_ms"] for q in pd.read_csv(DATA / "questions_test.csv")["question_text"]]
files = [LLM_PATH, EMB_DIR / EMB_ONNX_FILE, TOKENIZER_FILE]  # only what runs
size_mb = sum(p.stat().st_size for p in files) / 2**20

footprint = {
    "model_names": ["Qwen2.5-0.5B-Instruct q4_k_m (GGUF)", f"multilingual-e5-small ONNX ({EMB_ONNX_FILE})"],
    "model_size_mb": round(size_mb),
    "peak_ram_mb": round(peak_rss_mb()),
    "median_latency_ms_cpu": round(statistics.median(lat)),
    "offline": True,
}
(ROOT / "submission").mkdir(exist_ok=True)
(ROOT / "submission" / "H5_footprint.json").write_text(json.dumps(footprint, indent=2), encoding="utf-8")

details = {
    **footprint,
    "p95_latency_ms_cpu": round(sorted(lat)[max(0, int(0.95 * len(lat)) - 1)]),
    "load_time_ms": round(load_ms),
    "llm_threads": LLM_THREADS,
    "emb_threads": EMB_THREADS,
    "cpu": platform.processor() or platform.machine(),
    "logical_cpus": os.cpu_count(),
    "os": platform.platform(),
    "python": platform.python_version(),
}
(ROOT / "FULL_CODE" / "footprint_details.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
print(json.dumps(details, indent=2))
```

`FULL_CODE\scripts\export_rules.py` (**MODIFIED**: exports only approved rules, with their sources):

```python
# scripts/export_rules.py
import json
from config import ROOT
from ai.danger_rules import RULES, THRESHOLDS, NEGATIONS, CLAUSE_BREAKS, CONTEXT, APPROVED_BY, APPROVED_ON
from ai.glossary import GLOSSARY

if not (APPROVED_BY and APPROVED_ON):
    raise SystemExit("Danger rules are not approved yet; export them only after human review.")
bundle = {
    "version": "1",
    "approved_by": APPROVED_BY,
    "approved_on": APPROVED_ON,
    "thresholds": THRESHOLDS,
    "negations": sorted(NEGATIONS),
    "clause_breaks": CLAUSE_BREAKS,
    "context": CONTEXT,
    "rules": RULES,
    "glossary": GLOSSARY,
}
out = ROOT / "FULL_CODE" / "rules_bundle.json"
out.write_text(json.dumps(bundle, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"wrote {out} with {len(RULES)} rules")
```

`FULL_CODE\scripts\quantize_e5.py` (**NEW**, optional: create the file, but do **not** run it unless I approve):

```python
"""OPTIONAL: make a smaller int8 COPY of the e5 ONNX model. The original file is never changed.
Needs the 'onnx' package (pip install onnx) - install only after the human approves.
Usage (from FULL_CODE/):  python -m scripts.quantize_e5
Then use it with:          $env:H5_EMB_ONNX = "model_int8.onnx"
Check retrieval (python -m scripts.retrieval_check) with both files before choosing one."""

import sys
from config import EMB_DIR, EMB_ONNX_FILE

src = EMB_DIR / EMB_ONNX_FILE if len(sys.argv) < 2 else EMB_DIR / sys.argv[1]
dst = EMB_DIR / "model_int8.onnx" if len(sys.argv) < 3 else EMB_DIR / sys.argv[2]
if not src.exists():
    raise SystemExit(f"Not found: {src}")
if dst.exists():
    raise SystemExit(f"{dst.name} already exists; not overwriting it. Delete it yourself first if you want a new one.")
from onnxruntime.quantization import QuantType, quantize_dynamic

quantize_dynamic(str(src), str(dst), weight_type=QuantType.QInt8)
print(f"{dst.name}: {dst.stat().st_size / 2**20:.0f} MiB (from {src.name}, {src.stat().st_size / 2**20:.0f} MiB)")
```

**Validate.** Each footprint run answers all 200 test questions and takes several minutes. Run the phone-like measurement first, then the default one last, because the last run writes `submission\H5_footprint.json`:

```powershell
$env:H5_LLM_THREADS = "2"; $env:H5_EMB_THREADS = "1"
python -m scripts.footprint
Remove-Item Env:H5_LLM_THREADS, Env:H5_EMB_THREADS
python -m scripts.footprint
python -m scripts.export_rules
```

**Expected output:** each run prints the five submission keys (`model_names`, `model_size_mb`, `peak_ram_mb`, `median_latency_ms_cpu`, `offline`) plus details. With `model.onnx` in float32, `model_size_mb` is about 930; your RAM and latency depend on the laptop. `rules_bundle.json` is written.

Put both runs in `notes\results_log.md`. Then stop.

**Optional int8 copy (only with my "go"):** `python -m pip install onnx`, then `python -m scripts.quantize_e5`. It writes a new `models\e5_onnx\model_int8.onnx` and never changes `model.onnx`. Compare `python -m scripts.retrieval_check` with `$env:H5_EMB_ONNX = "model_int8.onnx"` set and unset, and keep int8 only if hit@2 does not drop.

=== END PROMPT 6 ===

---

=== START PROMPT 7 === [MODIFIED]

**Objective:** serve the assistant to the backend (Vidwan) and the mobile app (Rajeev) through a local API.

**File to create:** `FULL_CODE\api\__init__.py` (empty) and `FULL_CODE\api\main.py`:

```python
# api/main.py
import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from ai.pipeline import Assistant

NOTICE = "Clinician-assisting tool based on the provided protocols. It does not replace the ANM or MO."

app = FastAPI(title="Swasthya Saathi AI", version="1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(","),  # never "*"
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
bot = Assistant(use_llm=os.getenv("USE_LLM", "1") == "1")


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


class Citation(BaseModel):
    id: str
    title: str


class AskOut(BaseModel):
    answer_text: str
    cited_section_ids: list[str]
    citations: list[Citation]
    escalate: bool
    refused: bool
    route: str
    latency_ms: float
    notice: str


@app.get("/v1/health")
def health():
    return {"status": "ok", "offline": True}


@app.post("/v1/ask", response_model=AskOut)
def ask(body: AskIn):
    r = bot.ask(body.question)
    cites = [{"id": i, "title": bot.ret.by_id[i]["title"]} for i in r["cited_section_ids"] if i in bot.ret.by_id]
    keep = ("answer_text", "cited_section_ids", "escalate", "refused", "route", "latency_ms")
    return {**{k: r[k] for k in keep}, "citations": cites, "notice": NOTICE}


@app.get("/v1/sections/{sid}")
def section(sid: str):
    s = bot.ret.by_id.get(sid)
    if not s:
        raise HTTPException(status_code=404, detail="Unknown section")
    return {"id": s["id"], "title": s["title"], "text": s["text"]}
```

`FULL_CODE\scripts\export_openapi.py` (**NEW**: replaces a `python -c` command that breaks in PowerShell):

```python
"""Write the API schema for teammates. Usage (from FULL_CODE/): python -m scripts.export_openapi"""

import json
from config import ROOT
from api.main import app

out = ROOT / "FULL_CODE" / "api" / "openapi.json"
out.write_text(json.dumps(app.openapi(), indent=2), encoding="utf-8")
print(f"wrote {out}")
```

**Validate.** Terminal 1 (it keeps running), from `FULL_CODE\` with the environment loaded:

```powershell
uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Wait for `Application startup complete`. Then in terminal 2, from `FULL_CODE\` with the environment loaded:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/v1/health
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/v1/ask -ContentType "application/json" -Body '{"question": "3rd ANC kab hota hai?"}'
Invoke-RestMethod http://127.0.0.1:8000/v1/sections/ANC-1.2
```

Use a real leaf ID if `ANC-1.2` does not exist. Stop the server with Ctrl+C in terminal 1, then run:

```powershell
python -m scripts.export_openapi
```

**Expected output:** `status: ok, offline: True`. `/v1/ask` returns `answer_text`, `cited_section_ids`, `citations`, `escalate`, `refused`, `route`, `latency_ms` and `notice`. The section endpoint returns its text. Finally `wrote ...\api\openapi.json`. Then stop.

=== END PROMPT 7 ===

---

=== START PROMPT V1 === [NEW]

**Objective:** derive the daily visit-list rules from the protocols, for me to review. **Do not write rule code in this step.** (Skip V1 and V2 if a teammate owns the visit list.)

**File to create:** `FULL_CODE\scripts\register_profile.py`, a read-only profile of the register and the dev visit truth:

```python
"""Read-only profile of the household register, to prepare the VIS rule table.
Usage (from FULL_CODE/): python -m scripts.register_profile"""

import re
from collections import Counter

import pandas as pd

from config import DATA

reg = pd.read_csv(DATA / "household_register.csv", dtype=str, keep_default_na=False)
print(f"rows {len(reg)}, unique member_id {reg['member_id'].nunique()}, households {reg['household_id'].nunique()}")
print(
    f"exact duplicate rows: {reg.duplicated().sum()}; member_ids on more than one row: "
    f"{reg[reg.duplicated('member_id', keep=False)]['member_id'].nunique()}"
)

for col in ["child_vaccines", "td_doses"]:
    codes = Counter(part.split(":")[0].strip() for cell in reg[col] for part in cell.split(";") if part.strip())
    print(f"\n{col}: {len(codes)} distinct raw codes")
    print("  ", dict(sorted(codes.items())))

patterns = {
    "last_anc_bp": r"\d{2,3}/\d{2,3}",
    "last_bp_reading": r"\d{2,3}/\d{2,3}",
    "last_hb_gdl": r"\d+(\.\d+)?",
    "last_muac_cm": r"\d+(\.\d+)?",
    "last_rbs_mg_dl": r"\d+",
    "birth_weight_kg": r"\d+(\.\d+)?",
}
print("\nValues that are not normal readings (possible placeholders or mis-entries):")
for col, pat in patterns.items():
    odd = Counter(v for v in reg[col] if v and not re.fullmatch(pat, v.strip()))
    nums = pd.to_numeric(reg[col].str.extract(r"^(\d+(?:\.\d+)?)")[0], errors="coerce").dropna()
    print(
        f"  {col}: odd {dict(odd.most_common(8))}; numeric min {nums.min() if len(nums) else '-'}, "
        f"max {nums.max() if len(nums) else '-'}"
    )

for col in [
    "pregnant",
    "ncd_condition",
    "place_of_delivery",
    "bilateral_pitting_oedema",
    "td_booster_eligible",
    "relation",
]:
    print(f"\n{col}: {dict(Counter(reg[col]).most_common())}")

truth = pd.read_csv(DATA / "dev_truth_visit_list.csv", dtype=str)
print(f"\nDev truth: {len(truth)} rows; item codes used: {dict(Counter(truth['due_item']).most_common())}")
print(f"priority counts: {dict(Counter(truth['priority']))}; status counts: {dict(Counter(truth['status']))}")
```

Run `python -m scripts.register_profile`. Then read the VIS document line by line, plus the parts of ANC, IMM, HBNC, NUT and NCD that VIS refers to. Create `FULL_CODE\notes\vis_rule_table.md` with:

1. Every visit item code **exactly as VIS writes it** (for example `ANC-2`, `Penta-3`, `HBNC-D7`, `MUAC-check`, `BP-followup`). Check them against the codes in the dev truth.
2. For each item: who is eligible, how its due date is computed, what makes it high-risk, its leaf ID and an exact quote.
3. The definition of overdue, due today and due this week, and the three priorities, each quoted. Today is 2026-10-26 (Monday).
4. The register-cleaning rules VIS gives (vaccine code spellings, duplicates, placeholder readings), each quoted, next to what `register_profile` found.

**Expected output:** the file exists; every item and rule has a leaf ID and a quote.

**Human review checkpoint:** stop. I will reply "approved", or send corrections.

=== END PROMPT V1 ===

---

=== START PROMPT V2 === [NEW]

**Objective:** implement the visit list from the approved VIS table, for the whole register, and measure it against the dev truth.

**Files to create:**

`FULL_CODE\visit\__init__.py`: empty file.

`FULL_CODE\visit\register.py`: generic loading and parsing helpers (exactly this content):

```python
"""Load and clean data/household_register.csv for the visit list.
Generic helpers only. Cleaning choices (aliases, placeholder readings, duplicates) are
filled in visit/rules.py from the approved VIS table, never guessed here."""

import re
from datetime import date

import pandas as pd

from config import DATA, TODAY

TODAY_D = date.fromisoformat(TODAY)


def to_date(value):
    """'YYYY-MM-DD' -> date; anything empty or malformed -> None."""
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def split_multi(cell):
    """'3;7;14' -> ['3', '7', '14']; empty -> []."""
    return [p.strip() for p in str(cell or "").split(";") if p.strip()]


def norm_code(code, aliases=None):
    """Compare codes the way the scorer does: ignore case, spaces and hyphens."""
    key = re.sub(r"[\s\-]+", "", str(code)).upper()
    return (aliases or {}).get(key, key)


def parse_doses(cell, aliases=None):
    """'BCG:2026-09-27;OPV-0:2026-09-27' -> {'BCG': date, 'OPV0': date}. Keeps the earliest date per code."""
    doses = {}
    for part in split_multi(cell):
        code, _, when = part.partition(":")
        key, d = norm_code(code, aliases), to_date(when)
        if key and d and (key not in doses or d < doses[key]):
            doses[key] = d
    return doses


def parse_bp(value, placeholders=()):
    """'154/90' -> (154, 90); placeholders listed in VIS or malformed -> None."""
    text = str(value or "").strip()
    if not text or text in placeholders:
        return None
    m = re.fullmatch(r"(\d{2,3})\s*/\s*(\d{2,3})", text)
    return (int(m.group(1)), int(m.group(2))) if m else None


def to_float(value, placeholders=()):
    text = str(value or "").strip()
    if not text or text in placeholders:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def load_register():
    """All cells as text; empty cells as ''. Exact duplicate rows are dropped here;
    other duplicates (same member_id, different values) are reported for the VIS rule."""
    df = pd.read_csv(DATA / "household_register.csv", dtype=str, keep_default_na=False)
    before = len(df)
    df = df.drop_duplicates()
    dup_ids = df[df.duplicated("member_id", keep=False)]["member_id"].unique().tolist()
    return df, {"exact_duplicates_dropped": before - len(df), "member_ids_with_conflicting_rows": dup_ids}
```

`FULL_CODE\visit\rules.py`. Use this shape. Fill `WEEK_END_DAYS`, `CODE_ALIASES`, `PLACEHOLDER_READINGS` and `resolve_duplicates` from the approved table, and write one function per item group (ANC, Td, child vaccines, HBNC, MUAC, NCD). Each function returns the documented dicts, has a docstring quoting its VIS leaf, and sets `source_leaf`. **Leave the approval lines empty.**

```python
# visit/rules.py
# Visit-list rules, filled ONLY from the VIS table the human approved
# (FULL_CODE/notes/vis_rule_table.md). Every rule function names its VIS leaf in a
# docstring and in "source_leaf". No due window, threshold or item code is guessed.
from datetime import timedelta

from visit.register import TODAY_D, to_date, split_multi, parse_doses, parse_bp, to_float

# ---- Human approval: only a person fills these, after checking against VIS. ----
APPROVED_BY = ""
APPROVED_ON = ""  # YYYY-MM-DD

# ---- Values from VIS ------------------------------------------------------------------
WEEK_END_DAYS = None  # how many days after 2026-10-26 still count as "due this week"
CODE_ALIASES = {}  # register spellings -> VIS item code, keys as norm_code() makes them
PLACEHOLDER_READINGS = set()  # readings VIS says to treat as missing (exact text as in the register)


def resolve_duplicates(df):
    """Conflicting rows for one member_id. Replace this default (keep the most complete row)
    with the rule VIS gives, and quote VIS here."""
    filled = (df != "").sum(axis=1)
    return (
        df.assign(_filled=filled)
        .sort_values("_filled", ascending=False)
        .drop_duplicates("member_id")
        .drop(columns="_filled")
    )


# ---- Rule functions ---------------------------------------------------------------------
# Each takes one member (a dict of text cells from the register) and returns a list of
#   {"due_item": "<code exactly as in VIS>", "due_date": <date>, "high_risk": <bool>, "source_leaf": "VIS-x.y"}
# Return every item that is due or will fall due; build_visit_list.py keeps only those
# overdue, due today or due this week, and sets the priority.

RULE_FUNCTIONS = []  # e.g. [anc_visits, td_doses, child_vaccines, hbnc_visits, muac_checks, ncd_followups]
```

`FULL_CODE\visit\build_visit_list.py` (exactly this content):

```python
"""Build submission/H5_visit_list.csv for the WHOLE register.
Usage (from FULL_CODE/): python -m visit.build_visit_list"""

from datetime import timedelta

import pandas as pd

from config import ROOT
from visit import rules
from visit.register import TODAY_D, load_register


def status_of(due_date):
    """overdue / due_today / due_this_week, or None if not due yet (window from VIS)."""
    if due_date is None:
        return None
    if due_date < TODAY_D:
        return "overdue"
    if due_date == TODAY_D:
        return "due_today"
    if due_date <= TODAY_D + timedelta(days=rules.WEEK_END_DAYS):
        return "due_this_week"
    return None


def priority_of(status, high_risk):
    """As defined in the problem statement: 1 = high-risk & due/overdue,
    2 = due/overdue routine, 3 = due this week. Confirm against VIS."""
    if status == "due_this_week":
        return 3
    return 1 if high_risk else 2


def build():
    if not (rules.APPROVED_BY and rules.APPROVED_ON):
        raise SystemExit("visit/rules.py is not approved yet: a person must fill APPROVED_BY and APPROVED_ON.")
    if rules.WEEK_END_DAYS is None or not rules.RULE_FUNCTIONS:
        raise SystemExit("visit/rules.py needs WEEK_END_DAYS and RULE_FUNCTIONS from the approved VIS table.")
    df, report = load_register()
    df = rules.resolve_duplicates(df)
    rows = []
    for member in df.to_dict("records"):
        for rule in rules.RULE_FUNCTIONS:
            for item in rule(member):
                status = status_of(item["due_date"])
                if status:
                    rows.append(
                        {
                            "member_id": member["member_id"],
                            "due_item": item["due_item"],
                            "priority": priority_of(status, item["high_risk"]),
                            "status": status,
                            "due_date": item["due_date"].isoformat(),
                            "source_leaf": item["source_leaf"],
                            "village": member.get("village", ""),
                            "asha_id": member.get("asha_id", ""),
                        }
                    )
    out = pd.DataFrame(
        rows, columns=["member_id", "due_item", "priority", "status", "due_date", "source_leaf", "village", "asha_id"]
    )
    out = out.sort_values(["priority", "member_id", "due_item"]).drop_duplicates(["member_id", "due_item"])
    (ROOT / "submission").mkdir(exist_ok=True)
    out[["member_id", "due_item", "priority"]].to_csv(
        ROOT / "submission" / "H5_visit_list.csv", index=False, encoding="utf-8", lineterminator="\n"
    )
    out.to_csv(ROOT / "FULL_CODE" / "visit_list_details.csv", index=False, encoding="utf-8", lineterminator="\n")
    print(f"{len(out)} visit rows for {out['member_id'].nunique()} members; register report: {report}")
    print(out.groupby(["priority", "status"]).size().to_string())


if __name__ == "__main__":
    build()
```

`FULL_CODE\scripts\visit_eval.py`: the problem statement's formula on the dev households (exactly this content):

```python
"""Score submission/H5_visit_list.csv against the dev truth, using the formula in the
problem statement: 0.6 x F1 on (member_id, due_item) + 0.4 x priority accuracy.
evaluate.py is the official scorer; this script explains the misses.
Usage (from FULL_CODE/): python -m scripts.visit_eval"""

import re
import pandas as pd
from config import DATA, ROOT


def key(code):
    return re.sub(r"[\s\-]+", "", str(code)).lower()


truth = pd.read_csv(DATA / "dev_truth_visit_list.csv", dtype=str)
scope = set(pd.read_csv(DATA / "dev_truth_visit_scope.csv", dtype=str)["member_id"])
pred = pd.read_csv(ROOT / "submission" / "H5_visit_list.csv", dtype=str)
pred = pred[pred["member_id"].isin(scope)]
dups = pred.duplicated(["member_id", "due_item"]).sum()

T = {(r.member_id, key(r.due_item)): int(r.priority) for r in truth.itertuples()}
P = {(r.member_id, key(r.due_item)): int(r.priority) for r in pred.itertuples()}
tp = len(T.keys() & P.keys())
precision = tp / len(P) if P else 0.0
recall = tp / len(T) if T else 0.0
f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
prio = sum(1 for k, p in T.items() if P.get(k) == p) / max(len(T), len(pred))
print(f"truth rows {len(T)}  your rows in scope {len(pred)}  duplicates {dups}")
print(f"precision {precision:.3f}  recall {recall:.3f}  F1 {f1:.3f}  priority accuracy {prio:.3f}")
print(f"visit_list_score (approx.) = 0.6 x {f1:.3f} + 0.4 x {prio:.3f} = {0.6 * f1 + 0.4 * prio:.3f}")
for title, keys in (
    ("MISSING (in truth, not yours)", sorted(T.keys() - P.keys())),
    ("EXTRA (yours, not in truth)", sorted(P.keys() - T.keys())),
):
    print(f"\n{title}: {len(keys)}")
    for k in keys[:20]:
        print("  ", k)
wrong = [(k, P[k], T[k]) for k in sorted(T.keys() & P.keys()) if P[k] != T[k]]
print(f"\nWRONG PRIORITY: {len(wrong)}")
for k, mine, right in wrong[:20]:
    print(f"   {k}: yours {mine}, truth {right}")
```

`FULL_CODE\tests\test_visit_helpers.py` (exactly this content):

```python
from datetime import date, timedelta
from visit.register import split_multi, norm_code, parse_doses, parse_bp, to_float, to_date, TODAY_D
from visit.build_visit_list import status_of, priority_of
from visit import rules


def test_split_and_dates():
    assert split_multi("3;7; 14;") == ["3", "7", "14"]
    assert split_multi("") == []
    assert to_date("2026-10-26") == date(2026, 10, 26)
    assert to_date("not a date") is None


def test_codes_compare_like_the_scorer():
    assert norm_code("Penta-3") == norm_code("penta 3") == norm_code("PENTA3")


def test_doses_keep_earliest_date():
    d = parse_doses("BCG:2026-09-27;OPV-0:2026-09-27;BCG:2026-09-20")
    assert d == {"BCG": date(2026, 9, 20), "OPV0": date(2026, 9, 27)}


def test_placeholders_become_missing():
    assert parse_bp("154/90") == (154, 90)
    assert parse_bp("000/00", placeholders={"000/00"}) is None
    assert to_float("", ()) is None


def test_status_and_priority():
    assert TODAY_D == date(2026, 10, 26)
    assert status_of(TODAY_D - timedelta(days=1)) == "overdue"
    assert status_of(TODAY_D) == "due_today"
    if rules.WEEK_END_DAYS is not None:
        assert status_of(TODAY_D + timedelta(days=rules.WEEK_END_DAYS)) == "due_this_week"
        assert status_of(TODAY_D + timedelta(days=rules.WEEK_END_DAYS + 1)) is None
    assert priority_of("overdue", True) == 1
    assert priority_of("due_today", False) == 2
    assert priority_of("due_this_week", True) == 3
```

**Validate:**

```powershell
python -m pytest tests -q
```

Then stop for the **human review checkpoint**: I review `visit\rules.py` and fill its approval lines. After my "go":

```powershell
python -m visit.build_visit_list
python -m scripts.visit_eval
```

**Expected output:** all tests passed. The build prints rows per priority and status for the **whole** register. `visit_eval` prints precision, recall, F1, priority accuracy and the approximate visit score, followed by the MISSING, EXTRA and WRONG PRIORITY rows. `evaluate.py` remains the official number.

Propose fixes for one group of misses at a time; never edit the truth files. Then stop.

=== END PROMPT V2 ===

---

=== START PROMPT 8 === [MODIFIED]

**Objective:** protect the repository, write the README, make the final test submission, and prove the offline path.

1. **Network check** (from `FULL_CODE\`); the only expected match is the CORS default origin `http://localhost:3000` in `api\main.py`:

```powershell
Select-String -Path ai\*.py, api\*.py, scripts\*.py, visit\*.py -Pattern "https?://|requests\.|urllib|httpx"
```

2. **`.gitignore` at the project root:** create or update it with at least these lines. It must **not** contain `*.csv` or `*.jsonl`. If a `.gitignore` already exists, show me the difference and wait.

```
# pack data, models and environment: never committed
data/
models/
.venv/
.env
node_modules/
__pycache__/
.pytest_cache/
*.gguf
*.onnx
# generated
FULL_CODE/index/
FULL_CODE/visit_list_details.csv
submission_dev*/
score.json
# pack files kept locally only
baseline/
evaluate.py
download_models.py
MODELS.md
PACK_README.md
sample_submission/
```

3. **Test submission** (from `FULL_CODE\`; the footprint runs last):

```powershell
python -m ai.build_index
python -m pytest tests -q
python -m scripts.run_questions --split test
python -m scripts.validate_submission --split test
python -m visit.build_visit_list
python -m scripts.footprint
```

Expected: tests pass; `wrote 200 answers`; `OK: 200 answers, format valid`; the visit list written for the whole register; the footprint JSON. If a teammate owns the visit list, confirm their `submission\H5_visit_list.csv` has the header `member_id,due_item,priority`.

4. **Requirements file:**

```powershell
python -m pip freeze | Set-Content -Encoding utf8 requirements.txt
```

5. **README.md at the project root.** Renaming the pack's README to `PACK_README.md` is a risky action: ask first. Label the new file "AI draft – requires human review". Write these sections:
   - what it does;
   - safety design: rules before models, approvals, refusals, citations, human referral, clinician-assisting only;
   - setup for Windows: Python 3.12, `.venv`, `python -m pip install -r FULL_CODE\requirements.txt`, where to put `data\`, how to get the models (`download_models.py`, and how `model.onnx` was produced), `. .\FULL_CODE\env.ps1`;
   - every command to rebuild the index and the three submission files;
   - dev results, copied from `notes\results_log.md`;
   - the footprint table;
   - limits: synthetic data only, simplified protocols, not for clinical use;
   - who built which part.

6. **Offline proof: I run this myself.** Antigravity's agent needs the internet, so it cannot run while the laptop is offline. Give me these exact steps and wait:
   1. Turn on airplane mode.
   2. In a terminal: `. .\FULL_CODE\env.ps1`, `cd FULL_CODE`, `python -m scripts.check_env`, `python -m scripts.ask "3rd ANC kab hota hai?"`.
   3. Copy the output into `notes\offline_proof.md`.
   4. Turn airplane mode off, then paste the output to you.

**Expected output:** network check clean; validator OK; README sections present; the offline proof shows `ALL REQUIRED CHECKS PASSED` and an answer with no network. Then stop.

=== END PROMPT 8 ===

---

=== START PROMPT 9 === [NEW]

**Objective:** produce the final ZIP from a fresh git clone, as the submission rules require, and prove it contains only what it should.

Ask me for the team ID first, and use it for `<TEAMID>`. Every git command is a risky action: show it and wait for my "go".

From the project root:

```powershell
git status                                          # if "not a git repository": ask me, then run: git init
git add .gitignore README.md submission FULL_CODE
git status --short                                  # must NOT list data/, models/, .venv/, *.onnx, *.gguf
git commit -m "H5 Swasthya Saathi submission"
$clone = "$env:TEMP\zenith_fresh_clone"
git clone . $clone                                  # if $clone already exists, ask me before deleting it
Get-ChildItem $clone -Force | Select-Object Name
git -C $clone archive --format=zip --output "$HOME\Desktop\<TEAMID>_H5.zip" HEAD
tar -tf "$HOME\Desktop\<TEAMID>_H5.zip"
```

If `git commit` asks for your name and email, set them for this repository only (ask me): `git config user.name "..."` and `git config user.email "..."`.

**Expected output:**
- The clone's top level shows only `.git`, `.gitignore`, `FULL_CODE`, `README.md`, `submission` (and `LICENSE` if we added one).
- The ZIP listing shows `submission/H5_answers.jsonl`, `submission/H5_visit_list.csv`, `submission/H5_footprint.json`, `README.md` and the `FULL_CODE/` files.
- Nothing from `data/`, `models/` or `.venv/`, and no `.onnx` or `.gguf` files.

**Human review checkpoint:** stop. I open the ZIP and check it before uploading.

=== END PROMPT 9 ===

---

## 7. Human review checkpoints

The agent stops at each of these and waits. Only a person approves; the agent never fills an approval line.

| # | After prompt | What you check | How | You record |
| --- | --- | --- | --- | --- |
| 1 | 0B | Environment and models | Read `check_env` output: Python 3.12.6, `.venv`, three model files, `ALL REQUIRED CHECKS PASSED` | "next" |
| 2 | 1 | Every leaf section was parsed | `parse_check` counts equal the `### ` counts per file | "next" |
| 3 | 2A | **Danger-sign table** | Each row's quote, leaf ID and threshold, against the ESC text itself | "approved" in the chat |
| 4 | 2B | **Danger rules file** | `ai\danger_rules.py` matches the approved table; tests pass | You fill `APPROVED_BY` / `APPROVED_ON` |
| 5 | 3A | **Scope table** | Each category and in-protocol item, against SCP and the source documents | "approved" |
| 6 | 3B | **Scope file** | `ai\scope.py` matches the table; tests pass | You fill the approval lines |
| 7 | 5 | Error report | Nobody edits answers or truth; fixes target the biggest error group | Results log entry |
| 8 | 6 | Footprint plausibility | Model size matches section 3; RAM and latency plausible for the laptop | Results log entry |
| 9 | V1 | **VIS rule table** | Item codes, windows, priorities and cleaning rules, against VIS | "approved" |
| 10 | V2 | **Visit rules file** | `visit\rules.py` matches the table; tests pass | You fill the approval lines |
| 11 | 8 | README, `.gitignore`, offline proof | Read them yourself; run the offline proof yourself | `notes\offline_proof.md` |
| 12 | 9 | Final ZIP | Open it; only README, `submission/`, `FULL_CODE/`, `.gitignore` | Upload |

**Any later change** to `RULES`, `THRESHOLDS`, the scope values or the visit rules clears that file's approval lines, and repeats its checkpoint.

---

## 8. Testing and validation commands

Run from `FULL_CODE\` after `. .\FULL_CODE\env.ps1` (loaded once per terminal, from the project root).

| Command | Checks | Expected |
| --- | --- | --- |
| `python -m scripts.check_env` | Packages, data, models, ONNX inputs and outputs, embedding, LLM | `ALL REQUIRED CHECKS PASSED` |
| `python -m ai.build_index` | Index build | `N sections indexed, dimension 384` |
| `python -m scripts.parse_check` | Parser against the files | Leaf count equals the `### ` count per file |
| `python -m pytest tests -q` | All unit, source, gate, scope and visit tests | `… passed`, no failures |
| `python -m scripts.danger_dev_check` | Escalation gate on dev | `recall N/N`, `Dev gate OK` |
| `python -m scripts.retrieval_check` | Retrieval on dev | hit@1 and hit@2, plus misses |
| `python -m scripts.ask "…"` | One question end to end | Route, citations, answer, latency |
| `python -m scripts.run_questions --split dev` | Dev answers file | `wrote 40 answers` |
| `python -m scripts.validate_submission --split dev` | Format | `OK: 40 answers, format valid` |
| `python ..\evaluate.py --submission ..\submission_dev --truth ..\data\dev_truth.jsonl` | **Official score** | Report and `score.json` |
| `python -m scripts.error_report` | Every lost point | List of issues by category |
| `python -m visit.build_visit_list` | Visit list for the whole register | Rows per priority and status |
| `python -m scripts.visit_eval` | Visit list against dev truth | F1, priority accuracy, misses |
| `python -m scripts.footprint` | Size, RAM, latency | `H5_footprint.json` written |
| `python -m scripts.validate_submission --split test` | Final format | `OK: 200 answers, format valid` |

---

## 9. Evaluation workflow

1. **Change one thing at a time.** After each change run `pytest`, `danger_dev_check`, `run_questions --split dev`, `validate_submission`, `evaluate.py` and `error_report`, in that order.
2. **Fix errors in order of cost:** missed danger (it halves the score), then false escalation, refusal, citation, and key facts last.
3. **Log every run** in `notes\results_log.md`, copying only numbers that `evaluate.py` printed. Never estimate or fabricate a score.
4. **Never tune on the test set.** Do not hand-label test questions or edit generated answers. Dev has only 40 questions, so add your own made-up cases to the tests for every ESC sign: never real patient data.
5. **Keep the targets in view:** escalation recall 100% and false escalation ≤ 20% (aim for ≤ 10% on dev for margin). Also refusal accuracy, citation accuracy (≤ 2 leaf IDs), key facts in the first 400 characters, and the visit-list score.
6. **Safety net (optional).** Once the rules are final, collect the approved sign texts into `notes\sign_rows.json` and pass them to `Assistant(sign_rows=..., tau=...)`. Tune `tau` so dev recall stays 100% and false escalation stays under 10%. If no `tau` achieves both, fix the rules instead. The net can only add escalations, never remove one.
7. **Freeze before the final run:** rules, thresholds, scope and visit rules approved and unchanged. Regenerate the test files, run the validator, and commit.

---

## 10. CPU and offline optimisation

| Lever | How | Trade-off |
| --- | --- | --- |
| Lite mode | `--no-llm` (scripts) or `$env:USE_LLM = "0"` (API) | Answers in milliseconds; loses the one-line LLM explanation, while citations and facts come from the protocol sentence anyway |
| Threads | `$env:H5_LLM_THREADS`, `$env:H5_EMB_THREADS` | Fewer threads are slower but more phone-like; report both in the footprint |
| int8 embeddings (optional) | Prompt 6 optional step; `$env:H5_EMB_ONNX = "model_int8.onnx"` | About 335 MiB less on disk and less RAM; keep only if hit@2 does not drop |
| Short generation | `max_tokens=96`, `temperature=0`, sections cut to 900 characters, `n_ctx=2048` (in `ai/answer.py`) | Bounded latency and repeatable answers |
| One server worker | Run uvicorn without `--workers` | Each extra worker loads both models again |
| Exact small index | FAISS `IndexFlatIP` over ~107 sections | Exact and instant; approximate indexes add nothing at this size |
| Offline by design | `env.ps1` sets `HF_HUB_OFFLINE`; no network code (Prompt 8 check) | Nothing is downloaded at runtime |

On the 2-core test machine with float32 `model.onnx`, model files totalled 933 MiB and peak RAM about 1.5 GB. An answer took milliseconds on the rule path and without the LLM, and about 1.5–2 s with the LLM line. Measure your own laptop with Prompt 6; do not copy these numbers.

---

## 11. Final submission preparation

- [ ] Rules, scope and visit rules approved (all approval lines filled by you)
- [ ] `python -m pytest tests -q` passes
- [ ] Dev results logged from `evaluate.py`; dev gate passes
- [ ] `submission\H5_answers.jsonl`: one line per test question; validator `OK: 200 answers`
- [ ] `submission\H5_visit_list.csv`: whole register; header `member_id,due_item,priority`; item codes exactly as in VIS
- [ ] `submission\H5_footprint.json`: from the final configuration
- [ ] `README.md` (your own) at the root; the pack's renamed `PACK_README.md` and git-ignored
- [ ] `.gitignore` keeps `data/`, `models/`, `.venv/` out, but **not** `*.csv` or `*.jsonl`
- [ ] Offline proof done by you, with wifi off
- [ ] Fresh-clone ZIP built with Prompt 9 and opened by you
- [ ] The top level of the ZIP holds only `README.md`, `submission/`, `FULL_CODE/`, `.gitignore` (and `LICENSE` if any)

---

## 12. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `running scripts is disabled on this system` | PowerShell execution policy | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` (this window only), then `. .\FULL_CODE\env.ps1` |
| `python --version` is not 3.12.6 | `.venv` not active | `.\.venv\Scripts\Activate.ps1` from the project root |
| `ModuleNotFoundError: No module named 'config'` or `'ai'` | Run from the wrong folder, or as a file | `cd FULL_CODE`, then `python -m scripts.<name>` |
| `UnicodeEncodeError` with Hindi text | Console not in UTF-8 | `config.py` already reconfigures output; also load `env.ps1` (sets `PYTHONUTF8=1`) |
| `AttributeError: … has no attribute 'enable_truncation'` | Old embedder with tokenizers 1.x | Use the embedder from Prompt 1 of this revision |
| `DLL load failed` importing onnxruntime | Microsoft Visual C++ Redistributable missing | Install "Microsoft Visual C++ Redistributable 2015–2022 (x64)" from Microsoft (needs your approval) |
| ONNX output name not recognised | Unusual export | `check_env` prints the outputs; send them to the agent; do not re-export without approval |
| `RuntimeError: Not approved yet` | Approval lines empty | Review the file and fill `APPROVED_BY` / `APPROVED_ON` yourself |
| `ValueError: Fill THRESHOLDS from ESC` | A rule uses an empty threshold | Fill it from the approved table, with `leaf` and `quote` |
| `test_rule_sources` or `test_scope_sources` fails | A quote, ID or item is not in the protocols | Correct it from the protocol text; never weaken the test |
| `test_dev_gate` fails | A danger question missed, or too many false escalations | `python -m scripts.danger_dev_check` shows which; fix the rule |
| llama-cpp-python import or load error | Broken install or wrong path | Check the GGUF path in `config.py`; reinstall only with approval (section 2) |
| `[Errno 10048]` / address in use | Port 8000 busy | `--port 8001`, and use 8001 in the `Invoke-RestMethod` commands |
| `evaluate.py` exits with code 2 | Format error | `python -m scripts.validate_submission --split dev` names the line |
| `visit/rules.py is not approved yet` | Visit rules not reviewed | Prompt V2 checkpoint |
| `pip freeze > file` makes an unreadable file | Windows PowerShell 5.1 writes UTF-16 with `>` | Use `| Set-Content -Encoding utf8` |
| `git commit` asks for an identity | Git name and email not set | `git config user.name "…"` and `git config user.email "…"` in this repo (with approval) |
| Data or models appear in `git status` | `.gitignore` missing or wrong | Fix `.gitignore`; `git rm -r --cached data models` (with approval; does not delete files) |
| The agent rewrites given code or adds packages | Drift | Reply: "Use the code exactly as given in the prompt; follow AGENT_RULES.md" |
| The agent stops working during the offline proof | The agent itself needs internet | Expected: run the offline proof yourself (Prompt 8, step 6) |

---

## Appendix: change log from revision 1

| Area | Revision 1 | Revision 2 | Why |
| --- | --- | --- | --- |
| Python | 3.11, untested on 3.12 | Tested on 3.12.6; Windows 3.12 wheels checked for every compiled package | Your environment |
| tokenizers | Embedder used `enable_truncation` / `encode_batch` | Embedder supports tokenizers 0.x and 1.x (identical vectors on both) | tokenizers 1.0, which Python 3.12 installs today, removed that API; revision 1 would crash in Prompt 1 |
| ONNX model | Assumed `model_int8.onnx`; first output assumed token-level | Uses existing `model.onnx`; picks the output by name; int8 is an optional **new** file | Your files; no assumptions about precision or export type |
| Environment check | `check_models.py`; package list assumed | New Prompt 0B with `check_env.py`, which verifies packages, data and models by loading them | No unverified claims |
| Commands | bash, `curl`, `python -c`, `grep`, `>` | PowerShell, `Invoke-RestMethod`, small scripts, `Select-String`, `Set-Content` | Windows quoting and encoding problems |
| Encoding | Not handled | UTF-8 output in `config.py`, `PYTHONUTF8` in `env.ps1`, LF line endings in JSONL | Hindi text and Windows defaults |
| Rule traceability | Rules had IDs only | Every rule and threshold has source document, leaf ID and exact quote; tests verify them against the protocols | Requirement: no invented clinical values |
| Activation | Rules active once written | Pipeline, test-split patch, rules export and visit build all refuse to run until a person fills the approval lines | Requirement: human review before activation |
| Gate tests | Script only | `tests/test_dev_gate.py` asserts 100% recall and ≤ 20% false escalation | Requirement: tests for recall and false escalation |
| Footprint | `resource` module; temporary code edits for threads | psutil on Windows; threads through environment variables; counts the ONNX file actually used | Windows has no `resource`; no code edits to measure |
| Visit list | Not covered | New Prompts V1 (VIS table, review) and V2 (engine, evaluator, tests) | `H5_visit_list.csv` is 15% of the score and a required file |
| ZIP | Not covered | New Prompt 9: commit, fresh clone, `git archive`, content check | Submission rule: ZIP of a fresh git clone |
| Mentor workflow | Rules only | Eight-step protocol, risky-action list, objective / inspect / validate / expected / stop in every prompt | Beginner-friendly, step by step |
| Offline proof | The agent ran it | You run it, because the agent needs internet | The agent cannot work offline |
