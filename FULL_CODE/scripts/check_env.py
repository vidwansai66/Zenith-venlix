"""Verify the Python environment and the model files. Reads only; downloads and changes nothing.

Usage (from FULL_CODE/, with .venv active):
    python -m scripts.check_env            # full check, including a short LLM reply
    python -m scripts.check_env --no-llm   # skip loading the LLM
Exit code 0 = everything required is present and loads; 1 = something is missing.
"""

from __future__ import annotations

import platform
import sys
import time
from importlib import metadata
from pathlib import Path

from config import DATA, EMB_DIR, EMB_ONNX_FILE, LLM_PATH, ROOT, TOKENIZER_FILE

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


def version(pkg: str) -> str | None:
    try:
        return metadata.version(pkg)
    except metadata.PackageNotFoundError:
        return None


def mb(path: Path) -> float:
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
        if not v and group == "required":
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
        quant_ops = {
            "MatMulInteger",
            "DynamicQuantizeLinear",
            "QLinearMatMul",
            "QuantizeLinear",
            "DequantizeLinear",
        }
        found = sorted({n.op_type for n in model.graph.node} & quant_ops)
        print(f"  quantisation operators in the graph: {found or 'none (float model)'}")

if not problems:
    print("\n[embedding test]")
    import numpy as np
    import onnxruntime as ort
    import tokenizers
    from tokenizers import Tokenizer

    t = time.perf_counter()
    tok = Tokenizer.from_file(str(TOKENIZER_FILE))
    if hasattr(tok, "enable_truncation"):  # tokenizers 0.x
        tok.no_padding()
        tok.enable_truncation(256)
        pad_id = tok.token_to_id("<pad>")
        enc = tok.encode_batch(
            [
                "query: 3rd ANC kab hota hai?",
                "passage: Schedule of ANC check-ups during pregnancy.",
                "passage: Giving ORS to a child with diarrhoea.",
            ]
        )
    else:  # tokenizers 1.x
        from tokenizers import Truncation

        compiled = tok.compile()
        pad_id = compiled.token_to_id("<pad>")
        enc = compiled.encode_batch(
            [
                "query: 3rd ANC kab hota hai?",
                "passage: Schedule of ANC check-ups during pregnancy.",
                "passage: Giving ORS to a child with diarrhoea.",
            ],
            truncation=Truncation(max_length=256),
            padding=None,
        )
    pad_id = pad_id if pad_id is not None else 0
    width = max(len(e.ids) for e in enc)
    ids = np.full((len(enc), width), pad_id, dtype=np.int64)
    mask = np.zeros((len(enc), width), dtype=np.int64)
    for row, e in enumerate(enc):
        ids[row, : len(e.ids)] = e.ids
        mask[row, : len(e.ids)] = 1

    sess = ort.InferenceSession(str(emb_onnx), providers=["CPUExecutionProvider"])
    in_names = {i.name for i in sess.get_inputs()}
    feed = {"input_ids": ids, "attention_mask": mask}
    if "token_type_ids" in in_names:
        feed["token_type_ids"] = np.zeros_like(ids)

    outputs = {o.name: len(o.shape) for o in sess.get_outputs()}
    token_level = [n for n in ("last_hidden_state", "token_embeddings") if n in outputs]
    if token_level:
        out_name, pooled = token_level[0], False
    elif "sentence_embedding" in outputs:
        out_name, pooled = "sentence_embedding", True
    else:
        out_name = next(iter(outputs))
        pooled = outputs[out_name] == 2

    raw_out = sess.run([out_name], feed)[0]
    if pooled:
        vec = raw_out
    else:
        m = mask[..., None].astype(np.float32)
        vec = (raw_out * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
    v = (vec / np.linalg.norm(vec, axis=1, keepdims=True)).astype("float32")

    valid_nums = bool(np.isfinite(raw_out).all() and np.isfinite(v).all())
    sims = v[1:] @ v[0]
    print(f"  tokenizers {tokenizers.__version__}, inputs { {k: x.shape for k, x in feed.items()} }")
    print(
        f"  raw output '{out_name}' shape {raw_out.shape}, pooled shape {v.shape}, finite={valid_nums}, "
        f"{(time.perf_counter() - t) * 1000:.0f} ms including load"
    )
    print(
        f"  similarity: ANC passage {sims[0]:.3f}, ORS passage {sims[1]:.3f} "
        f"({'ok' if sims[0] > sims[1] else 'CHECK: ANC should score higher'})"
    )
    if not valid_nums:
        problems.append("embedding output contains NaN or Inf values")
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
        messages=[{"role": "user", "content": "Reply with one word: OK"}],
        max_tokens=8,
        temperature=0,
    )
    reply = out["choices"][0]["message"]["content"].strip()
    print(f"  loaded in {load_s:.1f} s; replied {reply!r} in {(time.perf_counter() - t) * 1000:.0f} ms")
    if not reply:
        problems.append("LLM returned an empty reply")

imported_forbidden = [m for m in ("torch", "transformers", "sentence_transformers", "optimum") if m in sys.modules]
if imported_forbidden:
    problems.append(f"forbidden modules imported at runtime: {imported_forbidden}")
else:
    print("\n[runtime isolation]")
    print("  ok   torch, transformers, sentence_transformers, optimum not imported")

print("\n" + ("ALL REQUIRED CHECKS PASSED" if not problems else "PROBLEMS:\n  - " + "\n  - ".join(problems)))
sys.exit(1 if problems else 0)
