# LegacyLens AI

**AI-powered legacy code understanding, bug-fix memory, and isolated application triage.**

Built for tech teams and regulated industries (including banking and fintech), **LegacyLens AI** learns an application's legacy codebase, architecture docs, and historical bug fixes inside a **strictly isolated per-application vault** — so data never crosses application boundaries.

When an error occurs (via stack trace, full log file, screenshot, or prompt), LegacyLens first checks **Bug Fix Memory** for an instant verified solution. If it is a new bug, it searches that single application's code and runbooks to propose a grounded root cause, patch diff, and verification checklist.

---

## How It Works

```mermaid
flowchart LR
    Input["Error Input<br/>(Text · Log File · Screenshot · Prompt)"] --> Scrub["Local Privacy Scrubber<br/>(JWT · PAN · JDBC · Keys · PII)"]
    Scrub --> Memory{"Bug Fix Memory<br/>(Per-App Vault)"}
    Memory -- "Known Bug Match" --> Instant["Instant Verified Solution<br/>+ Past Incident Diff"]
    Memory -- "New Bug" --> Search["Hybrid Search (FTS5 + Vector)<br/>App Source Code + Docs"]
    Search --> LLM["Hybrid AI / Offline Fallback<br/>(Ollama · Gemini · OpenAI · Claude)"]
    LLM --> Fix["Grounded Root Cause + Patch Diff<br/>Save to Memory on Verify"]
```

---

## Key Capabilities

- **Strict Single-App Vault Isolation:** Each onboarded application (`app_id`) gets its own directory (`vaults/<app_id>/`) containing `manifest.json`, `vault.db` (SQLite + FTS5 + vector embeddings + Bug Fix Memory), and `audit.jsonl`. Queries never cross application boundaries.
- **Instant Known-Bug Solver (Bug Fix Memory):** Two-stage matcher normalizes volatile timestamps, UUIDs, thread names, hashes, and shifted line numbers for deterministic matching (`exact_signature` / `normalized_trace`), with a semantic similarity fallback.
- **Doc & Code-Grounded Diagnosis:** Parses legacy code and runbooks to pinpoint root causes and generate patches grounded in actual symbols and line numbers.
- **Polyglot Legacy Ingestion + Incremental Indexing:**
  - **Java / Spring / JSP:** AST-level class, annotation, constructor, and method parsing (`javalang`), plus JSP/Spring XML.
  - **Mainframe & Polyglot:** COBOL (`.cbl`, `.cob`, `.cpy`) paragraphs/programs, JCL (`.jcl`) steps, Python AST, C/C++/C#, SQL, YAML/Properties, Markdown, and PDFs (`pypdf`).
  - **Incremental Updates:** SHA-256 file hashing skips unchanged files automatically on re-index.
- **Multimodal Error Input:**
  - **Text / Stack Trace**
  - **Entire Log Files (`.log`, `.txt`, `.json`):** Strips `INFO`/`DEBUG` noise and deduplicates repeated error bursts.
  - **Screenshots (`.png`, `.jpg`, `.webp`):** Extracts text via Vision LLMs, native offline macOS Vision OCR (`macos_ocr.swift`), or Tesseract OCR (in Docker).
  - **Natural Language Prompts**
- **Banking-Grade Privacy Controls:**
  - Local regex/Luhn scrubber strips API keys, JWTs, auth headers, PostgreSQL & Oracle thin JDBC passwords, emails, card/PAN numbers, SSNs, bank account identifiers, and non-localhost IPv4 addresses before inference.
  - Per-vault and global **`strict_local_only`** toggle hard-blocks external cloud APIs.
- **Team RBAC (Optional):** Built-in SQLite + PBKDF2-HMAC + HMAC-SHA256 authentication with `admin`, `engineer`, and `viewer` roles scoped to specific `allowed_apps` vaults.

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python, FastAPI, Pydantic v2, SQLite (FTS5 + NumPy vector search), `javalang`, `pypdf`, Pillow |
| **Frontend** | Next.js 15, React 19, TypeScript, Tailwind CSS, Lucide Icons |
| **AI Providers** | Local **Ollama** (air-gapped), Google **Gemini**, **OpenAI**, **Anthropic**, or Offline Grounded Fallback |
| **OCR** | Vision LLMs, native macOS Vision (`macos_ocr.swift`), Tesseract OCR (Docker) |
| **Deployment** | `./start.sh` (local) · Docker & Docker Compose (`--profile local-ai`) |

---

## Quick Start

### Option 1 — Local Development (macOS / Linux)

1. **Create environment config** (optional — defaults to local mode):
   ```bash
   cp .env.example .env
   ```
   *(Optionally add `GEMINI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY` in `.env`, or run local Ollama.)*

2. **Start Backend & Frontend:**
   ```bash
   ./start.sh
   ```
   This starts FastAPI on `http://127.0.0.1:8000` and Next.js on `http://localhost:3000`, then opens the web UI automatically.

### Option 2 — Docker Compose (Including Optional Air-Gapped Ollama)

```bash
# Standard (use your API keys or offline retrieval mode)
docker compose up --build

# 100% Air-Gapped with local Ollama container
docker compose --profile local-ai up --build
```

Open `http://localhost:3000`.

---

## Try It in 30 Seconds (Built-in Demo Banking App)

No legacy codebase handy? LegacyLens ships with a realistic Java/Spring settlement service in [`sample_legacy_app/`](sample_legacy_app):

1. Open `http://localhost:3000` and click **Load Demo Banking App (Java/Spring)**.
2. In the **Bug Triage Workbench**, try:
   - **1. Known Bug (Instant Memory Match):** Triggers an immediate verified fix from Bug Fix Memory.
   - **2. New Bug + PII Redaction:** Scrubs PII locally, retrieves `FeeCalculator.java` + `RUNBOOK.md`, diagnoses the issue, and lets you save the fix to Bug Fix Memory.
   - **Entire Log File:** Upload [`sample_legacy_app/sample_logs/eod_batch_crash.log`](sample_legacy_app/sample_logs/eod_batch_crash.log) to test noisy log burst extraction.

---

## Project Structure

```text
LegecyLens/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI REST routes (/api/vaults, /triage, /auth, /demo)
│   │   ├── auth/           # PBKDF2-HMAC + HMAC token RBAC & per-vault authorization
│   │   ├── diagnosis/      # Triage orchestrator (Bug Memory -> Hybrid RAG -> Diagnosis)
│   │   ├── ingestion/      # Java/Spring AST, COBOL/JCL, Python, C/C++/C#, Doc/PDF indexer
│   │   ├── input/          # Log burst extractor, screenshot Vision/OCR, native macOS OCR
│   │   ├── llm/            # Ollama, Gemini, OpenAI, Anthropic, offline fallback & embeddings
│   │   ├── memory/         # Two-stage normalized signature + semantic Bug Fix Memory
│   │   ├── privacy/        # Local secret, credential, JWT, PAN & PII scrubber
│   │   └── vault/          # Strict per-app SQLite FTS5 + vector store & audit logger
│   ├── tests/              # Unit, isolation, RBAC, and evaluation benchmark tests
│   └── Dockerfile
├── frontend/               # Next.js Triage Workbench, Knowledge Browser & RBAC UI
├── sample_legacy_app/      # Built-in Java/Spring/JSP/SQL banking demo & sample crash logs
├── docs/                   # Architecture & phase documentation
├── docker-compose.yml
├── .env.example
└── start.sh
```

---

## Key Configuration (`.env`)

| Variable | Default | Description |
|---|---|---|
| `LEGACYLENS_VAULTS_DIR` | `vaults` | Root directory for isolated per-app vaults |
| `LEGACYLENS_REDACTION_ENABLED` | `true` | Enables local PII/secret scrubbing before triage |
| `LEGACYLENS_STRICT_LOCAL_ONLY` | `false` | Hard-blocks all outbound cloud LLM/embedding calls |
| `LEGACYLENS_AUTH_ENABLED` | `false` | Enables multi-user RBAC & per-vault access control |
| `LEGACYLENS_LLM_PROVIDER` | `ollama` | `ollama` \| `gemini` \| `openai` \| `anthropic` \| `mock` |
| `LEGACYLENS_LLM_MODEL` | `qwen2.5-coder:7b` | Model identifier for active LLM provider |
| `LEGACYLENS_OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama endpoint |

---

## Running Tests & Verification

```bash
# Backend unit, isolation, RBAC, and evaluation benchmarks
cd backend
.venv/bin/python -m pytest -v

# Frontend production build & type-check
cd frontend
npm run build
```
