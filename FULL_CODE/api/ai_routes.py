"""Canonical FastAPI router and shared Assistant singleton for Swasthya Saathi AI (/v1/*).

Provides `/v1/health`, `/v1/ask`, and `/v1/sections/{sid}` over the 6-gate offline RAG pipeline
with multilingual preprocessing and response localization (`api/multilingual.py`).
"""

from __future__ import annotations

import os
import sys
import threading
import uuid
from functools import lru_cache
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi import Path as ApiPath
from pydantic import BaseModel, Field, model_validator

from ai.pipeline import Assistant, load_section_lookup
from api.multilingual import detect_language, expand_for_pipeline, localize_reply
from config import INDEX, LLM_PATH, REFERRAL_FACILITY

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

NOTICE = "Clinician-assisting tool based on the provided protocols. It does not replace the ANM or MO."

router = APIRouter(prefix="/v1", tags=["Swasthya Saathi AI Assistant"])

_ASK_LOCK = threading.Lock()


class AskIn(BaseModel):
    question: Optional[str] = Field(default=None, description="Standard question field")
    question_text: Optional[str] = Field(default=None, description="Frontend AIAskRequest question field")
    member_id: Optional[str] = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _validate_question(self) -> "AskIn":
        raw = self.question_text if self.question_text is not None else self.question
        if raw is None or not raw.strip():
            raise ValueError("Provide a non-empty 'question' or 'question_text' (2 to 1000 characters).")
        trimmed = raw.strip()
        if len(trimmed) < 2 or len(trimmed) > 1000:
            raise ValueError("Question length must be between 2 and 1000 characters.")
        self.question = trimmed
        self.question_text = trimmed
        return self


class Citation(BaseModel):
    id: str
    title: str


class AskOut(BaseModel):
    question_id: str
    answer_text: str
    cited_section_ids: List[str]
    citations: List[Citation]
    escalate: bool
    refused: bool
    route: str
    urgency: Optional[str] = None
    category: str
    latency_ms: float
    notice: str
    redirect_target: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class HealthOut(BaseModel):
    status: str
    offline: bool
    service: str
    model: str
    llm_loaded: bool
    sections_count: int


class SectionOut(BaseModel):
    id: str
    section_id: str
    title: str
    text: str
    content: str
    document: str = ""


# Preserve backward-compatible aliases for existing imports.
AIAskRequest = AskIn
AIAskResponse = AskOut
AIHealthOut = HealthOut
ProtocolSectionOut = SectionOut


@lru_cache(maxsize=1)
def get_section_lookup() -> Dict[str, Dict[str, Any]]:
    return load_section_lookup(INDEX)


@lru_cache(maxsize=1)
def get_assistant() -> Assistant:
    """Create and reuse one shared offline Assistant instance across all HTTP requests."""
    main_mod = sys.modules.get("api.main")
    assistant_cls = getattr(main_mod, "Assistant", Assistant) if main_mod is not None else Assistant
    return assistant_cls(
        use_llm=os.getenv("USE_LLM", "1") == "1",
        require_human_approval=False,
        index_dir=INDEX,
    )


_ORIGINAL_GET_ASSISTANT = get_assistant


def _resolve_assistant(request: Request) -> Any:
    override = request.app.dependency_overrides.get(_ORIGINAL_GET_ASSISTANT)
    if override is not None:
        return override()
    return get_assistant()


def _section_lookup(request: Request, bot: Any = None) -> Dict[str, Dict[str, Any]]:
    if bot is not None:
        by_id = getattr(bot, "by_id", None)
        if by_id:
            return by_id
        ret = getattr(bot, "ret", None)
        if ret is not None and getattr(ret, "by_id", None):
            return ret.by_id
    if request.app.dependency_overrides.get(_ORIGINAL_GET_ASSISTANT) is None:
        return get_section_lookup()
    return {}


@router.get("/health", response_model=HealthOut)
def ai_health(request: Request) -> HealthOut:
    sections = get_section_lookup()
    has_override = request.app.dependency_overrides.get(_ORIGINAL_GET_ASSISTANT) is not None
    was_monkeypatched = get_assistant is not _ORIGINAL_GET_ASSISTANT
    already_loaded = _ORIGINAL_GET_ASSISTANT.cache_info().currsize > 0
    lazy_mode = os.getenv("H5_LAZY_LOAD", "0") == "1"

    if lazy_mode and not (has_override or was_monkeypatched or already_loaded):
        return HealthOut(
            status="ok",
            offline=True,
            service="swasthya-saathi-ai",
            model="deferred-lazy-load",
            llm_loaded=False,
            sections_count=len(sections),
        )

    bot = _resolve_assistant(request)
    ans_obj = getattr(bot, "ans", None) or getattr(bot, "answerer", None)
    llm_loaded = getattr(ans_obj, "llm", None) is not None
    if llm_loaded and LLM_PATH.exists():
        model_name = LLM_PATH.name
    elif llm_loaded:
        model_name = "local-llm"
    else:
        model_name = "extractive-fallback"

    return HealthOut(
        status="ok",
        offline=True,
        service="swasthya-saathi-ai",
        model=model_name,
        llm_loaded=llm_loaded,
        sections_count=len(sections),
    )


@router.post("/ask", response_model=AskOut)
def ask_assistant(body: AskIn, request: Request) -> AskOut:
    question = body.question or ""
    lang = detect_language(question)
    pipeline_question = expand_for_pipeline(question, lang)

    bot = _resolve_assistant(request)
    with _ASK_LOCK:
        result = bot.ask(pipeline_question)

    by_id = _section_lookup(request, bot) or get_section_lookup()
    cited_ids = list(result.get("cited_section_ids") or result.get("source_ids") or [])
    cites = [Citation(id=sid, title=str(by_id[sid].get("title", ""))) for sid in cited_ids if sid in by_id]

    category = str(result.get("category") or "")
    urgency = result.get("urgency")
    escalate = bool(result.get("escalate", False))
    refused = bool(result.get("refused", False))

    redirect_target: Optional[str] = None
    if refused:
        redirect_target = "PHC Medical Officer / Supervising ANM"
    elif escalate:
        redirect_target = (
            "PHC Medical Officer (Same Day)" if urgency == "SAME_DAY_MO" else f"{REFERRAL_FACILITY} (108/102)"
        )

    localized_answer, lang_meta = localize_reply(result, lang)

    metadata: Dict[str, Any] = {
        "status": result.get("status"),
        "route": category,
        "category": category,
        "urgency": urgency,
        "reason": result.get("reason", ""),
        "danger_hits": result.get("danger_hits", []),
        "retrieval_scores": result.get("retrieval_scores", []),
        **lang_meta,
    }
    if body.member_id:
        metadata["member_id"] = body.member_id
    if redirect_target:
        metadata["redirect_target"] = redirect_target

    return AskOut(
        question_id=f"q-{uuid.uuid4().hex[:12]}",
        answer_text=localized_answer,
        cited_section_ids=cited_ids,
        citations=cites,
        escalate=escalate,
        refused=refused,
        route=category,
        urgency=urgency,
        category=category,
        latency_ms=float(result.get("latency_ms") or 0.0),
        notice=NOTICE,
        redirect_target=redirect_target,
        metadata=metadata,
    )


@router.get("/sections/{sid}", response_model=SectionOut)
def get_protocol_section(
    request: Request,
    sid: str = ApiPath(..., min_length=2, max_length=64),
) -> SectionOut:
    bot = None
    if (
        request.app.dependency_overrides.get(_ORIGINAL_GET_ASSISTANT) is not None
        or get_assistant is not _ORIGINAL_GET_ASSISTANT
        or _ORIGINAL_GET_ASSISTANT.cache_info().currsize > 0
    ):
        bot = _resolve_assistant(request)

    sections = _section_lookup(request, bot) or get_section_lookup()
    sec = sections.get(sid)
    if sec is None:
        upper_id = sid.strip().upper()
        for key, candidate in sections.items():
            if key.upper() == upper_id:
                sec = candidate
                break

    if sec is None:
        raise HTTPException(status_code=404, detail=f"Protocol section '{sid}' not found.")

    sec_id = str(sec.get("id", sid))
    text = str(sec.get("text", ""))
    return SectionOut(
        id=sec_id,
        section_id=sec_id,
        title=str(sec.get("title") or ""),
        text=text,
        content=text,
        document=str(sec.get("doc") or ""),
    )
