"""Tests for hybrid BM25 + FAISS retrieval (Prompt 4)."""

import json
from pathlib import Path

import faiss
import numpy as np
import pytest

from ai.embedder import E5Onnx
from ai.retrieve import RetrievalResult, Retriever
from config import EMB_DIR, EMB_ONNX_FILE, INDEX, TOKENIZER_FILE

SECTIONS = {s["id"]: s for s in json.loads((INDEX / "sections.json").read_text(encoding="utf-8"))}


def _require_e5_model() -> None:
    required = (EMB_DIR / EMB_ONNX_FILE, Path(TOKENIZER_FILE))
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        pytest.skip(f"Requires local E5 ONNX model resources not tracked in git: {', '.join(missing)}")


class _FakeEmbedder:
    dim = 384

    def query(self, q):
        v = np.ones((1, 384), dtype="float32")
        return v / np.linalg.norm(v)


def test_real_retriever_english_hinglish_hindi_and_exact_ids():
    _require_e5_model()
    emb = E5Onnx(EMB_DIR)
    ret = Retriever(emb)

    # English query
    r_en = ret.search("When is the 3rd ANC check-up done?", k=3)
    assert r_en and all(isinstance(x, RetrievalResult) for x in r_en)
    assert [x.rank for x in r_en] == [1, 2, 3]
    assert all(x.section_id in SECTIONS for x in r_en)
    assert "ANC-1.2" in [x.section_id for x in r_en[:2]]

    # Hinglish query
    r_hl = ret.search("kam wajan wala bachcha 1.9 kg nehlana kab hai", k=3)
    assert "HBNC-2.2" in [x.section_id for x in r_hl[:2]]

    # Hindi Devanagari query
    r_hi = ret.search("दस्त में ORS कितना देना है", k=3)
    assert any(x.section_id.startswith("CHD-1") for x in r_hi[:2])

    # Deterministic repeatability and no duplicate section IDs
    r_en_2 = ret.search("When is the 3rd ANC check-up done?", k=3)
    assert [x.section_id for x in r_en] == [x.section_id for x in r_en_2]
    assert len({x.section_id for x in r_en}) == len(r_en)


def test_empty_query_and_irrelevant_query():
    _require_e5_model()
    emb = E5Onnx(EMB_DIR)
    ret = Retriever(emb)
    assert ret.search("") == []
    assert ret.search("   \n ") == []

    r_rel = ret.search("3rd ANC kab hota hai?", k=3)
    r_irr = ret.search("best fertilizer for wheat crop in October", k=3)
    assert r_rel[0].bm25_score > 0
    assert r_irr[0].bm25_score == 0.0
    assert ret.search("what is the capital of France?", k=2)[0].similarity < 0.80


def test_missing_index_and_mismatch_errors(tmp_path):
    fake_emb = _FakeEmbedder()
    with pytest.raises(FileNotFoundError, match="sections"):
        Retriever(fake_emb, index_dir=tmp_path)

    (tmp_path / "sections.json").write_text(
        json.dumps(
            [
                {
                    "id": "ANC-1.1",
                    "title": "t",
                    "text": "hello",
                    "doc": "ANC",
                    "index_text": "hello",
                }
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(FileNotFoundError, match="FAISS"):
        Retriever(fake_emb, index_dir=tmp_path)

    # Index vector count mismatch (2 vectors for 1 section)
    idx = faiss.IndexFlatIP(384)
    idx.add(np.zeros((2, 384), dtype="float32"))
    faiss.write_index(idx, str(tmp_path / "faiss.index"))
    with pytest.raises(ValueError, match="count mismatch"):
        Retriever(fake_emb, index_dir=tmp_path)

    # Embedding dimension mismatch (index=4, embedder=384)
    idx4 = faiss.IndexFlatIP(4)
    idx4.add(np.zeros((1, 4), dtype="float32"))
    faiss.write_index(idx4, str(tmp_path / "faiss.index"))
    with pytest.raises(ValueError, match="dimension mismatch"):
        Retriever(fake_emb, index_dir=tmp_path)


def test_duplicate_section_id_deduplication(tmp_path):
    (tmp_path / "sections.json").write_text(
        json.dumps(
            [
                {
                    "id": "ANC-1.1",
                    "title": "First",
                    "text": "early registration",
                    "doc": "ANC",
                    "index_text": "early registration",
                },
                {
                    "id": "ANC-1.1",
                    "title": "Dup",
                    "text": "early registration dup",
                    "doc": "ANC",
                    "index_text": "early registration",
                },
                {
                    "id": "ANC-1.2",
                    "title": "Second",
                    "text": "four visits",
                    "doc": "ANC",
                    "index_text": "four visits",
                },
            ]
        ),
        encoding="utf-8",
    )
    idx = faiss.IndexFlatIP(384)
    idx.add(np.ones((3, 384), dtype="float32") / np.sqrt(384.0))
    faiss.write_index(idx, str(tmp_path / "faiss.index"))

    ret = Retriever(_FakeEmbedder(), index_dir=tmp_path)
    hits = ret.search("early registration", k=5)
    ids = [h.section_id for h in hits]
    assert ids == ["ANC-1.1", "ANC-1.2"]
    assert len(ids) == len(set(ids))


def test_word_boundary_glossary():
    from ai.glossary import expand

    # Substring guard: "maa" must not match "maayke" or "maana"
    assert "mother" not in expand("maayke chala gaya tha")
    assert "mother" not in expand("overdue maana jaata hai")


def test_four_dev_retrieval_misses():
    _require_e5_model()
    ret = Retriever(E5Onnx(EMB_DIR))
    cases = [
        (
            (
                "didi, meri ek beneficiary 8 mahine ki pregnant hai, "
                "kal jaanch me uska Hb 8.6 aaya hai, koi takleef nahi bata rahi"
            ),
            "ANC-3.1",
        ),
        (
            "kam wajan wala bachcha hai 1.9 kg, doodh accha pee raha hai, active hai, nehlana hai",
            "HBNC-2.2",
        ),
        (
            (
                "list me ek bachche ka Penta-2 pichhle mahine se baaki dikh raha hai, "
                "wo ghar pe nahi milta, tika kab overdue maana jaata hai?"
            ),
            "VIS-1.3",
        ),
        (
            (
                "ek parivar delivery ke baad maayke chala gaya tha, BCG chhoot gaya tha, "
                "unka bachcha ab 8 mahine ka hai, ghar pe khel raha hai"
            ),
            "IMM-2.1",
        ),
    ]
    for query, expected_id in cases:
        top2 = [h.section_id for h in ret.search(query, k=2)]
        assert expected_id in top2, (query, expected_id, top2)
