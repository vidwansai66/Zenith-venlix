"""Canonical offline FastAPI service for the Swasthya Saathi AI/RAG engine.

Run locally from FULL_CODE/:
    uvicorn api.main:app --host 127.0.0.1 --port 8000

Kept cleanly separate from Vidwan's data service (api.data_app on port 8001) and from the
Android APK's independent on-device AI runtime (SwasthyaAiPlugin / SwasthyaAiEngine).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ai.pipeline import Assistant  # noqa: F401  (re-exported for spy/DI tests)
from api.ai_routes import NOTICE, get_assistant
from api.ai_routes import router as ai_router

__all__ = ["Assistant", "NOTICE", "_allowed_origins", "app", "get_assistant"]

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

DEFAULT_ALLOWED_ORIGINS = (
    "https://localhost,capacitor://localhost,http://localhost,http://localhost:3000,http://127.0.0.1:3000"
)


def _allowed_origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGINS", DEFAULT_ALLOWED_ORIGINS)
    origins = [o.strip() for o in raw.split(",") if o.strip() and o.strip() != "*"]
    return origins or ["http://localhost:3000", "http://127.0.0.1:3000"]


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if os.getenv("H5_LAZY_LOAD", "0") != "1":
        get_assistant()
    yield


def create_app() -> FastAPI:
    application = FastAPI(
        title="Swasthya Saathi AI",
        version="1.0.0",
        description=(
            "Offline-capable 6-gate clinical AI/RAG assistant for ASHA workers "
            "(deterministic danger sign escalation, out-of-scope refusal, hybrid E5+BM25 "
            "retrieval, Qwen2.5-0.5B, multilingual Telugu/Tenglish/Hindi/Hinglish/English)."
        ),
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins(),
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @application.exception_handler(FileNotFoundError)
    async def missing_index_handler(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": f"AI index or model asset not found: {exc}"},
        )

    application.include_router(ai_router)
    return application


app = create_app()
