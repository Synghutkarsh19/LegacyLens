# LegacyLens AI — Architecture & Phase-Wise Development Guide

## Architectural Decisions (Approved)
1. **Hybrid AI + Banking Privacy Model:** Supports air-gapped local **Ollama** models as well as **Gemini**, **OpenAI**, and **Anthropic** APIs, protected by a local PII/secret scrubber (`backend/app/privacy/redactor.py`) and a `strict_local_only` toggle (both global and per-app vault).
2. **Tech Stack:** **FastAPI** (Python) backend + **Next.js** (React + TypeScript + Tailwind CSS) frontend.
3. **Storage & Strict Isolation:** Each onboarded application receives its own isolated directory (`vaults/<app_id>/`) containing `manifest.json`, `vault.db` (SQLite + FTS5 + NumPy vector embeddings + Bug Fix Memory), and `audit.jsonl`. Queries never cross application boundaries.
4. **Priority Legacy Stack:** **Java / Spring / JSP** via AST parsing (`javalang` for classes, annotations, constructors, and methods) plus structured chunking for JSP, Spring XML, SQL, YAML/properties, Markdown, and PDFs.

---

## Development Phases Implemented

| Phase | Scope | Key Modules |
|---|---|---|
| **Phase 0** | Repo initialization, env config, dependencies | `backend/app/config.py`, `.env.example`, `start.sh` |
| **Phase 1** | Isolated App Vaults + Java/Spring & Doc Ingestion | `backend/app/vault/manager.py`, `backend/app/vault/store.py`, `backend/app/ingestion/java_parser.py`, `backend/app/ingestion/indexer.py` |
| **Phase 2** | Two-Stage Bug Fix Memory | `backend/app/memory/bug_memory.py` |
| **Phase 3** | Multimodal Input (Text, Log Burst Extractor, Screenshot Vision/OCR, Prompt) + Local PII Scrubber | `backend/app/input/normalizer.py`, `backend/app/privacy/redactor.py` |
| **Phase 4** | Hybrid LLM Providers & Grounded Diagnosis Orchestrator | `backend/app/llm/providers.py`, `backend/app/llm/embeddings.py`, `backend/app/diagnosis/engine.py` |
| **Phase 5** | Next.js Triage Workbench, Knowledge Browser & Bug Memory UI | `frontend/src/app/page.tsx`, `frontend/src/components/*` |
| **Phase 6** | Automated Unit & API Integration Tests + Sample Legacy App | `backend/tests/*`, `sample_legacy_app/*` |
