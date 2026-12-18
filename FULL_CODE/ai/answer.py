"""Grounded answer generation using local Qwen GGUF via llama-cpp-python (Prompt 4).

CPU-only, offline, deterministic (temperature=0). Never imports torch or transformers,
never invents clinical thresholds/doses/section IDs, and fails safely on missing
evidence or model errors.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ai.glossary import expand
from ai.kb import table_to_sentences
from ai.normalize import bm_tokens as _bm_tokens
from config import LLM_PATH, LLM_THREADS, MAX_ANSWER_CHARS, MAX_CITATIONS

SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
NUM = re.compile(r"\d+(?:\.\d+)?")
SEC_ID_RE = re.compile(r"\b([A-Z]{2,4}-\d+\.\d+)\b")

SYSTEM = (
    "You assist ASHA and ANM health workers. Answer ONLY from the supplied protocol text. "
    "Copy all numbers, thresholds, durations, and section IDs exactly as written. "
    "Use simple practical language (English or Hinglish matching the question). "
    "At most 2 short sentences. Never invent doses, thresholds, or referral rules. "
    "If the supplied protocol text does not answer the question, reply exactly: NOT_IN_PROTOCOL"
)

INSUFFICIENT_FALLBACK = (
    "The protocol does not have enough information to answer this safely. "
    "Please ask the Medical Officer at the PHC (or your ANM) (SCP-1.2, SCP-1.3)."
)


@dataclass
class AnswerOutput:
    text: str
    source_ids: list[str] = field(default_factory=list)
    insufficient: bool = False
    used_llm: bool = False
    grounded_ok: bool = True
    error: str | None = None


def clean_md(s: str) -> str:
    return re.sub(r"[*_`#>|]+", "", s).strip(" -•:")


def _sec_dict(sec: Any) -> dict[str, str]:
    if isinstance(sec, dict):
        return {
            "id": sec["id"],
            "title": sec.get("title", ""),
            "text": sec.get("text", ""),
            "doc": sec.get("doc", sec["id"].split("-")[0]),
            "local_terms": " ".join(sec.get("local_terms", []) or ()),
        }
    meta = getattr(sec, "section", {}) or {}
    sid = getattr(sec, "section_id", meta.get("id", ""))
    return {
        "id": sid,
        "title": getattr(sec, "section_title", meta.get("title", "")),
        "text": getattr(sec, "text", meta.get("text", "")),
        "doc": meta.get("doc", sid.split("-")[0]),
        "local_terms": " ".join(meta.get("local_terms", []) or ()),
    }


def _sent_tokens(text: str) -> set[str]:
    """Tokenize sentences/queries while also splitting hyphenated clinical codes (e.g. JE-endemic)."""
    out: list[str] = []
    for t in _bm_tokens(text):
        out.append(t)
        if "-" in t or "/" in t:
            out.extend(p for p in re.split(r"[-–—/]+", t) if len(p) > 1)
    return set(out)


def trim_word_boundary(text: str, max_chars: int) -> str:
    """Clip text cleanly at a whitespace boundary within max_chars."""
    s = (text or "").strip()
    if max_chars <= 0 or len(s) <= max_chars:
        return s
    cut = s[:max_chars]
    sp = cut.rfind(" ")
    if sp >= max_chars // 2:
        return cut[:sp].rstrip(" ,;:-")
    return cut.strip()


def extractive(question: str, sections: list[Any], max_chars: int = 355) -> str:
    """Select the best matching protocol sentences verbatim from retrieved sections."""
    secs = [_sec_dict(s) for s in sections[:2]]
    if not secs:
        return ""
    q = _sent_tokens(expand(question))
    cands = []
    for rank, sec in enumerate(secs):
        title_overlap = len(q & _sent_tokens(sec["title"]))
        for j, sent in enumerate(SPLIT.split(table_to_sentences(sec["text"]))):
            sent = clean_md(sent)
            if len(sent) < 8:
                continue
            st = _sent_tokens(sent)
            ov = len(q & st)
            # Lexical overlap + precision density boost (favors concise specific protocol rules over
            # long boilerplate paragraphs on tie) + title overlap + tiny numeric tie-breaker - rank penalty.
            prec = ov / max(1, len(st))
            score = ov + 1.0 * prec + 0.25 * title_overlap + (0.10 if NUM.search(sent) else 0.0) - 0.85 * rank
            cands.append((score, rank, j, sent))

    # Select top-scoring sentences greedily within budget first so high-relevance items
    # (e.g. later table rows) are not displaced by lower-scoring earlier rows, then sort by order.
    ranked = sorted(cands, key=lambda x: (-x[0], x[1], x[2]))
    chosen_entries: list[tuple[float, int, int, str]] = []
    used_len = 0
    for item in ranked:
        sent = item[3]
        add_len = len(sent) + (1 if chosen_entries else 0)
        if not chosen_entries or (len(chosen_entries) < 4 and used_len + add_len <= max_chars):
            chosen_entries.append(item)
            used_len += add_len
            if len(chosen_entries) >= 4:
                break

    chosen_entries.sort(key=lambda x: (x[1], x[2]))
    core = " ".join(item[3] for item in chosen_entries).strip()
    if not core:
        core = clean_md(secs[0]["text"])
    return trim_word_boundary(core, max_chars)


def grounded(answer: str, sections: list[Any]) -> bool:
    """Verify Qwen text is non-empty, did not refuse, and invented no numbers or IDs."""
    if not answer or "NOT_IN_PROTOCOL" in answer.upper():
        return False
    secs = [_sec_dict(s) for s in sections[:2]]
    allowed_ids = {s["id"] for s in secs}
    cited_in_text = set(SEC_ID_RE.findall(answer))
    if not cited_in_text.issubset(allowed_ids):
        return False
    src_text = " ".join(f"{s['id']} {s['title']} {s['text']}" for s in secs)
    src_nums = set(NUM.findall(src_text))
    return all(n in src_nums for n in NUM.findall(answer))


class Answerer:
    def __init__(
        self,
        llm_path: Path | str | None = LLM_PATH,
        threads: int = LLM_THREADS,
        llm: Any = None,
        require_llm: bool = False,
    ):
        self.load_error: str | None = None
        if llm is not None:
            self.llm = llm
        elif llm_path is not None:
            path = Path(llm_path)
            if not path.exists():
                msg = f"Local Qwen model not found at {path}"
                if require_llm:
                    raise FileNotFoundError(msg)
                self.llm = None
                self.load_error = msg
            else:
                try:
                    from llama_cpp import Llama

                    self.llm = Llama(
                        model_path=str(path),
                        n_ctx=2048,
                        n_threads=threads,
                        n_gpu_layers=0,
                        seed=42,
                        verbose=False,
                    )
                except Exception as exc:  # noqa: BLE001
                    if require_llm:
                        raise
                    self.llm = None
                    self.load_error = str(exc)
        else:
            self.llm = None

    def phrase(self, question: str, sections: list[Any]) -> str:
        if not self.llm:
            return ""
        secs = [_sec_dict(s) for s in sections[:2]]
        context = "\n\n".join(f"[{s['id']}] {s['title']}\n{s['text'][:900]}" for s in secs)
        out = self.llm.create_chat_completion(
            messages=[
                {"role": "system", "content": SYSTEM},
                {
                    "role": "user",
                    "content": f"Protocol text:\n{context}\n\nQuestion: {question}",
                },
            ],
            max_tokens=96,
            temperature=0,
        )
        return out["choices"][0]["message"]["content"].strip()

    def answer(
        self,
        question: str,
        sections: list[Any],
        allow_extractive_on_llm_error: bool = True,
    ) -> AnswerOutput:
        secs = [_sec_dict(s) for s in sections[:MAX_CITATIONS] if _sec_dict(s)["id"]]
        if not secs or not any(s["text"].strip() for s in secs):
            return AnswerOutput(
                text=INSUFFICIENT_FALLBACK,
                source_ids=["SCP-1.3", "SCP-1.2"],
                insufficient=True,
                used_llm=False,
                grounded_ok=False,
            )

        cite = [s["id"] for s in secs[:MAX_CITATIONS]]
        core = extractive(question, secs, max_chars=360)
        base_text = f"{core} ({cite[0]})"

        if self.llm is None:
            if self.load_error and not allow_extractive_on_llm_error:
                return AnswerOutput(
                    text=INSUFFICIENT_FALLBACK,
                    source_ids=["SCP-1.3", "SCP-1.2"],
                    insufficient=True,
                    used_llm=False,
                    grounded_ok=False,
                    error=self.load_error,
                )
            return AnswerOutput(
                text=base_text[:MAX_ANSWER_CHARS],
                source_ids=cite,
                insufficient=False,
                used_llm=False,
                grounded_ok=True,
                error=self.load_error,
            )

        try:
            extra = self.phrase(question, secs)
        except Exception as exc:  # noqa: BLE001
            if not allow_extractive_on_llm_error:
                return AnswerOutput(
                    text=INSUFFICIENT_FALLBACK,
                    source_ids=["SCP-1.3", "SCP-1.2"],
                    insufficient=True,
                    used_llm=False,
                    grounded_ok=False,
                    error=str(exc),
                )
            return AnswerOutput(
                text=base_text[:MAX_ANSWER_CHARS],
                source_ids=cite,
                insufficient=False,
                used_llm=False,
                grounded_ok=True,
                error=str(exc),
            )

        if "NOT_IN_PROTOCOL" in extra.upper():
            # Respect NOT_IN_PROTOCOL when the expanded query shares no meaningful lexical
            # tokens with the retrieved protocol sections (including table sentences/local terms).
            q_toks = set(_bm_tokens(expand(question)))
            s_toks = set(
                _bm_tokens(
                    " ".join(f"{s['title']} {table_to_sentences(s['text'])} {s.get('local_terms', '')}" for s in secs)
                )
            )
            if not (q_toks & s_toks):
                return AnswerOutput(
                    text=INSUFFICIENT_FALLBACK,
                    source_ids=["SCP-1.3", "SCP-1.2"],
                    insufficient=True,
                    used_llm=True,
                    grounded_ok=False,
                )
            return AnswerOutput(
                text=base_text[:MAX_ANSWER_CHARS],
                source_ids=cite,
                insufficient=False,
                used_llm=True,
                grounded_ok=True,
            )

        if grounded(extra, secs):
            combined = f"{base_text} {extra}"
            # Keep base protocol sentence + numbers intact within 400 chars;
            # append extra only if it fits cleanly without slicing mid-number.
            if len(combined) <= MAX_ANSWER_CHARS:
                return AnswerOutput(text=combined, source_ids=cite, used_llm=True, grounded_ok=True)
            # If extra is concise and grounded itself while core starts, prefer core + cite
            return AnswerOutput(
                text=base_text[:MAX_ANSWER_CHARS],
                source_ids=cite,
                used_llm=True,
                grounded_ok=True,
            )

        # Ungrounded LLM output -> discard LLM text and keep verified extractive protocol sentence.
        return AnswerOutput(
            text=base_text[:MAX_ANSWER_CHARS],
            source_ids=cite,
            insufficient=False,
            used_llm=True,
            grounded_ok=False,
        )
