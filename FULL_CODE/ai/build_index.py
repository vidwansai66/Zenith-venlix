from __future__ import annotations

import json

import faiss

from ai.embedder import E5Onnx
from ai.kb import index_text, parse_protocols
from config import EMB_DIR, INDEX


def build_index() -> tuple[int, int]:
    """Parse protocol Markdown files, compute E5 passage embeddings, and write sections/FAISS index."""
    secs = parse_protocols()
    for s in secs:
        s["index_text"] = index_text(s)
    INDEX.mkdir(parents=True, exist_ok=True)
    (INDEX / "sections.json").write_text(json.dumps(secs, ensure_ascii=False, indent=1), encoding="utf-8")

    emb = E5Onnx(EMB_DIR).passages([s["index_text"] for s in secs])
    index = faiss.IndexFlatIP(emb.shape[1])  # exact search; vectors are normalised, so IP = cosine
    index.add(emb)
    faiss.write_index(index, str(INDEX / "faiss.index"))
    return len(secs), int(emb.shape[1])


if __name__ == "__main__":
    n_secs, dim = build_index()
    print(n_secs, "sections indexed, dimension", dim)
