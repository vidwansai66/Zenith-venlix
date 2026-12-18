"""Standalone FastAPI application exposing Vidwan's Backend & Data Engineering endpoints.

Run locally from FULL_CODE/:
    uvicorn api.data_app:app --host 127.0.0.1 --port 8001
"""

from __future__ import annotations

import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.visit_routes import router as visit_router
from api.voice_call_routes import router as voice_call_router
from data_engine.vis_parser import VISParseError


def create_app() -> FastAPI:
    app = FastAPI(
        title="Swasthya Saathi Data & Visit-List API",
        version="1.0.0",
        description=(
            "Offline, deterministic backend data API for Chandrapuri Block ASHA daily visit lists, "
            "households, and member context (synthetic hackathon data; fixed reference date 2026-10-26)."
        ),
    )
    allowed = [
        o.strip()
        for o in os.getenv(
            "ALLOWED_ORIGINS",
            "https://localhost,capacitor://localhost,http://localhost,http://localhost:3000,http://127.0.0.1:3000",
        ).split(",")
        if o.strip() and o.strip() != "*"
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @app.exception_handler(FileNotFoundError)
    @app.exception_handler(VISParseError)
    async def missing_dataset_handler(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "detail": (
                    "Synthetic dataset is not available in data/. "
                    "Place ashas.csv, households.csv, household_register.csv, and protocols/ into data/."
                )
            },
        )

    app.include_router(visit_router)
    app.include_router(voice_call_router)
    return app


app = create_app()
