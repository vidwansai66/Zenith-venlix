# Swasthya Saathi / MedShield Documentation Index

## Core Technical Documentation
- [API_CONTRACT.md](API_CONTRACT.md) — HTTP endpoints, schemas, and status codes for AI (`:8000`) and Data (`:8001`) FastAPI services.
- [DATA_PIPELINE.md](DATA_PIPELINE.md) — Deterministic Chandrapuri Block CSV loading, cleaning, VIS parsing, and visit-list generation pipeline.
- [OFFLINE_ARCHITECTURE.md](OFFLINE_ARCHITECTURE.md) — On-device Android/Capacitor architecture combining local SQLite storage, Vosk voice input, OCR, and llama.cpp/ONNX AI inference.
- [OFFLINE_DATA_CONTRACT.md](OFFLINE_DATA_CONTRACT.md) — Schema and synchronization contract for offline SQLite packages and `/v1/data/sync/*` batches.
- [MODELS.md](MODELS.md) — Pinned offline LLM (`Qwen2.5-0.5B-Instruct` GGUF) and embedding (`multilingual-e5-small` ONNX) specifications, licences, and caching instructions.
- [INTEGRATION_HANDOFF.md](INTEGRATION_HANDOFF.md) — Backend-to-AI and backend-to-frontend integration boundaries and local run steps.
- [FRONTEND_INTEGRATION_HANDOFF.md](FRONTEND_INTEGRATION_HANDOFF.md) — React/TypeScript frontend workspace structure, API adapters, and UI component integration notes.
- [OFFLINE_INTEGRATION_HANDOFF.md](OFFLINE_INTEGRATION_HANDOFF.md) — Offline APK SQLite engine, local operational date, and sync queue handoff details.

## Supporting Documentation Folders
- `reports/` — Historical phase build reports, evaluation audits, gap registers, and Android physical-device test and benchmark logs.
- `ai_usage/` — Prompt specifications (`BUILD_PROMPTS.md`) and AI engineering guardrails (`AGENT_RULES.md`) preserved and declared under Guide 12.
