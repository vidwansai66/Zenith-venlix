"""Hybrid offline retriever combining BM25 and E5 ONNX + FAISS (Prompt 4).

Validates index presence, vector count, and embedding dimension before search.
Uses reciprocal rank fusion (RRF) deterministically and removes duplicate section IDs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import faiss
import numpy as np
from rank_bm25 import BM25Okapi

from ai.glossary import expand
from ai.normalize import bm_tokens as _bm_tokens
from config import INDEX

if TYPE_CHECKING:
    from ai.embedder import E5Onnx


@dataclass
class RetrievalResult:
    section_id: str
    section_title: str
    text: str
    similarity: float
    rrf_score: float
    bm25_score: float
    rank: int
    section: dict = field(default_factory=dict, repr=False)


class Retriever:
    def __init__(self, embedder: E5Onnx, index_dir: Path | str = INDEX) -> None:
        if embedder is None:
            raise ValueError("embedder must not be None")
        idx_dir = Path(index_dir)
        sec_path = idx_dir / "sections.json"
        faiss_path = idx_dir / "faiss.index"
        if not sec_path.exists():
            raise FileNotFoundError(f"Missing sections metadata: {sec_path}. Run `python -m ai.build_index` first.")
        if not faiss_path.exists():
            raise FileNotFoundError(f"Missing FAISS index: {faiss_path}. Run `python -m ai.build_index` first.")

        self.secs = json.loads(sec_path.read_text(encoding="utf-8"))
        if not self.secs:
            raise ValueError(f"Sections metadata is empty: {sec_path}")
        self.by_id = {s["id"]: s for s in self.secs}
        self.bm25 = BM25Okapi([_bm_tokens(s["index_text"]) for s in self.secs])
        self.index = faiss.read_index(str(faiss_path))
        if self.index.ntotal != len(self.secs):
            raise ValueError(
                f"Index count mismatch: faiss.index has {self.index.ntotal} vectors "
                f"but sections.json has {len(self.secs)} sections"
            )
        emb_dim = getattr(embedder, "dim", None)
        if emb_dim is not None and int(emb_dim) != int(self.index.d):
            raise ValueError(
                f"Embedding dimension mismatch: embedder produces {emb_dim} dims, FAISS index expects {self.index.d}"
            )
        self.emb = embedder

    def search(
        self,
        question: str,
        q_vec: np.ndarray | None = None,
        k: int = 5,
        pool: int = 20,
        c: int = 60,
    ) -> list[RetrievalResult]:
        raw_q = question.strip()
        if not raw_q:
            return []
        q = expand(raw_q)
        n_secs = len(self.secs)
        bm = self.bm25.get_scores(_bm_tokens(q))
        bm_max = float(bm.max()) if n_secs else 0.0
        bm_norm = bm / bm_max if bm_max > 0 else bm

        # Light boost for high-IDF literal domain tokens (e.g. specific vaccine codes like BCG)
        # so conversational Hinglish context does not bury sparse exact protocol entities.
        rare_toks = [t for t in _bm_tokens(raw_q) if self.bm25.idf.get(t, 0.0) > 3.1]
        if rare_toks:
            bm_rare = self.bm25.get_scores(rare_toks)
            rare_max = float(bm_rare.max())
            rare_norm = bm_rare / rare_max if rare_max > 0 else bm_rare
        else:
            rare_norm = np.zeros(n_secs, dtype="float64")

        if q_vec is None:
            q_vec = self.emb.query(q)
        q_vec = np.asarray(q_vec, dtype="float32")
        if q_vec.ndim == 1:
            q_vec = q_vec[None, :]
        if q_vec.shape[1] != self.index.d:
            raise ValueError(
                f"Query vector dimension mismatch: got {q_vec.shape[1]}, FAISS index expects {self.index.d}"
            )

        cos, emb_rank = self.index.search(q_vec, n_secs)
        cos_vec = np.zeros(n_secs, dtype="float64")
        for i, s in zip(emb_rank[0], cos[0], strict=False):
            if i >= 0:
                cos_vec[int(i)] = float(s)
        cmin, cmax = float(cos_vec.min()), float(cos_vec.max())
        cos_norm = (cos_vec - cmin) / (cmax - cmin + 1e-9) if cmax > cmin else np.zeros(n_secs, dtype="float64")
        fused = 0.65 * bm_norm + 0.35 * cos_norm + 0.25 * rare_norm

        # Deterministic sort: highest hybrid score, then highest cosine, then section index
        ordered = sorted(range(n_secs), key=lambda i: (-float(fused[i]), -float(cos_vec[i]), i))
        results: list[RetrievalResult] = []
        seen_ids: set[str] = set()
        for idx in ordered:
            sec = self.secs[idx]
            sid = sec["id"]
            if sid in seen_ids:
                continue
            seen_ids.add(sid)
            results.append(
                RetrievalResult(
                    section_id=sid,
                    section_title=sec["title"],
                    text=sec["text"],
                    similarity=round(float(cos_vec[idx]), 6),
                    rrf_score=round(float(fused[idx]), 6),
                    bm25_score=round(float(bm[idx]), 6),
                    rank=len(results) + 1,
                    section=sec,
                )
            )
            if len(results) >= k:
                break
        return results
