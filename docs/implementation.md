# EcoLoopChain — Implementation Plan

This implementation plan translates [architecture.md](file:///d:/Eco_Loop/docs/architecture.md) and [problemStatement.md](file:///d:/Eco_Loop/docs/problemStatement.md) into 10 concrete phases. Every phase strictly uses **free, open-source tools and free-tier services** within their quota limits.

---

## Phase 0 — Setup
- **Goal**: Initialize the local development environment, repository structure, free-tier accounts, and environment configuration.
- **Tasks**:
  - Initialize Git repository with Python 3.11 virtual environment (`venv` or `uv`).
  - Install core free/open-source dependencies: `fastapi`, `uvicorn`, `jinja2`, `pandas`, `numpy`, `networkx`, `ortools`, `fastembed`, `onnxruntime`, `pillow`, `opencv-python`, `pytesseract`, `qrcode`, `pytest`, `supabase`, `groq`, `python-dotenv`.
  - Create `.env` (and `.env.example`) for `SUPABASE_URL`, `SUPABASE_KEY`, and `GROQ_API_KEY` (never commit `.env`).
  - Set up free-tier **Supabase** project and **Groq** API key.
  - Scaffold project directories: `app/`, `ingestion/`, `agents/`, `templates/`, `static/`, `tests/`, `Data/`.
- **Exit Criteria**:
  - `uvicorn app.main:app --reload` starts cleanly on localhost.
  - Supabase connection and Groq API ping succeed using `.env` credentials.

---

## Phase 1 — Load and Clean the Data
- **Goal**: Ingest, normalize, and validate all public and internal seed datasets into structured, queryable tables.
- **Tasks**:
  - Load `Data/Database of IS Solutions_v3.0.xlsx` (`Database IS Solutions` sheet, 1,949+ rows) using Pandas.
  - Extract and normalize ReMA Specifications (`Data/2026-January-ReMA_ISRI_Specifications.pdf`), Cambridge IS cases, and CPCB reference stats.
  - Create and validate internal synthetic/seed CSVs (`factories.csv`, `manufacturers.csv`, `waste_inventory.csv`, `manufacturer_demand.csv`, `material_compatibility.csv`, `quality_standards.csv`, `quality_reports.csv`, `market_prices.csv`, `processing_facilities.csv`, `material_transformation_rules.csv`, `transactions.csv`), clearly labeled as synthetic.
  - Load normalized reference tables into **Supabase PostgreSQL** (staying within the 500 MB free-tier limit).
  - Build the **NetworkX** directed graph from `material_transformation_rules.csv` encoding valid direct and multi-stage recovery pathways and yields.
- **Exit Criteria**:
  - All datasets load without schema errors; synthetic records are explicitly tagged.
  - Supabase tables are populated and NetworkX graph builds with at least one verified multi-stage pathway.

---

## Phase 2 — Chunking
- **Goal**: Segment unstructured text from IS case studies, ReMA specifications, and reference documents into retrieval-ready chunks using **Hybrid Document-Aware Chunking** with rich metadata.
- **Tasks**:
  - **SYMBA IS Solutions (`symba_is_solutions.csv`)**: Use **Record-Level Chunking (1 row = 1 chunk)**, prepending structured fields (`Category`, `IS Solution`, `Industrial Sector`, `Secondary raw materials`, `Waste`, `Country`, `Single Score`) to `Description` so each case fits within `BAAI/bge-small-en-v1.5`'s 512-token window without splitting context.
  - **ReMA Specifications & Reference PDF (`rema_specifications.csv`, `reference_document.csv`)**: Use **Recursive Sentence-Boundary Chunking** (~1,600 chars / ~400 tokens per chunk with ~200 chars / ~50-token overlap) to prevent silent truncation on long pages while preserving grade definitions.
  - Attach structured metadata to every chunk: `chunk_id`, `source`, `category`, `industrial_sector`, `material_tags`, `country`, `single_score`, `page`, and `reference`.
  - Save the deduplicated chunked corpus to `data/processed/chunks.jsonl`.
- **Exit Criteria**:
  - Chunking script produces `data/processed/chunks.jsonl` with 100% metadata coverage, zero empty chunks, and all chunks within token bounds.

---

## Phase 3 — Embeddings and Vector Database
- **Goal**: Generate vector embeddings locally for free using **FastEmbed (`BAAI/bge-small-en-v1.5`)** and store them with metadata in **Supabase** (plus a local mirror in `data/supabase/`).
- **Tasks**:
  - Use **FastEmbed** (`BAAI/bge-small-en-v1.5`, 384-dim, ONNX Runtime on CPU, zero PyTorch, zero API key) to embed all chunks from `data/processed/chunks.jsonl`.
  - Store embeddings and metadata in **Supabase** (`pgvector` table `knowledge_chunks`, within the 500 MB free-tier limit) when `SUPABASE_URL` and `SUPABASE_KEY` are configured in `.env`.
  - Persist a local mirror of the vector database (`embeddings.npy`, `chunks_with_embeddings.jsonl`, and `schema.sql`) inside `data/supabase/` so the app works offline and loads in < 3 seconds on Render's free tier.
- **Exit Criteria**:
  - Local embedding generation completes without paid APIs or PyTorch.
  - Embeddings and metadata are saved in `data/supabase/` (and synced to Supabase when credentials are present), and top-k semantic search returns relevant results.

---

## Phase 4 — Retrieval
- **Goal**: Implement a **Two-Stage Hybrid Retrieval Pipeline** (metadata pre-filtering + semantic cosine similarity + strict no-match threshold) over `data/supabase/` with zero LLM dependency.
- **Tasks**:
  - **Stage 1 (Metadata Pre-Filtering)**: Filter `chunks_metadata.jsonl` by `material_tags` (`Plastic`, `Metal`, `Textile`, `Paper and cardboard`, `Wood`), `source`, `country`, or `industrial_sector`. If 0 candidates remain, return `no_match` immediately.
  - **Stage 2 (Semantic Scoring)**: Embed the query on CPU with `BAAI/bge-small-en-v1.5` and compute cosine similarity against the filtered `embeddings.npy` subset, returning top-k results with `reference` and `single_score`.
  - **Stage 3 (No-Match Guardrail)**: Enforce a minimum cosine similarity threshold (`0.58`). If the top score is below `0.58`, return `no_match` (*"No relevant industrial reuse cases or specifications matched your query"*).
- **Exit Criteria**:
  - Retrieval module runs on CPU in < 50ms per query, enforces metadata filters, returns top-5 scored results for valid queries, and cleanly returns `no_match` for out-of-domain queries.

---

## Phase 5 — Generation with Groq
- **Goal**: Integrate Groq's free-tier API (`openai/gpt-oss-20b`, `temperature=0.2`, `max_tokens=500`, zero local RAM overhead) for grounded RAG recommendations, NL demand parsing, and explainable decisions—with deterministic fallback.
- **Tasks**:
  - Configure `.env` with `GROQ_MODEL=openai/gpt-oss-20b`, `GROQ_TEMPERATURE=0.2`, `GROQ_MAX_TOKENS=500`, `GROQ_FALLBACK_MODEL=llama-3.1-8b-instant`, and `SESSION_SECRET`.
  - Enforce the grounded **System Prompt**: recommend *only* what `HybridRetriever` returns, cite exact `chunk_id` and `source`, never compute math/inventory, never certify purity, and explicitly state when `status == "no_match"`.
  - Implement `agents/generator.py` with automatic deterministic fallback if `GROQ_API_KEY` is missing, rate-limited, or unavailable.
- **Exit Criteria**:
  - In-domain queries return grounded recommendations citing retrieved chunks; out-of-domain queries cleanly report no match; fallback mode works when Groq is unavailable.

---

## Phase 6 — Guardrails
- **Goal**: Enforce plain-code pre-retrieval and post-LLM guardrails with zero extra libraries or paid services, alongside human-in-the-loop controls.
- **Tasks**:
  - **Pre-Retrieval Question Guardrail (`check_question`)**:
    - Reject empty or overly short queries (< 3 chars).
    - Block prohibited waste categories (`hazardous`, `radioactive`, `biomedical`, `toxic`, `explosive`, `asbestos`, `medical waste`).
    - Strip/block prompt-injection patterns (`ignore previous instructions`, `system prompt`, `jailbreak`, `bypass`).
  - **Post-LLM Answer Guardrail (`check_answer`)**:
    - Verify that `match` answers cite at least one retrieved `chunk_id` or `source`—otherwise fall back to deterministic grounded output.
    - Block false purity certification claims (`100% pure`, `certified pure`, `guaranteed chemical purity`).
    - Enforce `no_match` consistency: never allow invented recommendations when retrieval returned `no_match`.
  - **System & Transaction Guardrails**: Deterministic Python/OR-Tools for all math/inventory, provenance tagging (`AI-estimated`, `simulated`, `self-reported`, `independently verified`), and human approval before transaction confirmation.
- **Exit Criteria**:
  - `agents/guardrails.py` blocks hazardous/injection queries pre-retrieval, validates citations and purity claims post-LLM, and passes automated checks.

---

## Phase 7 — UI
- **Goal**: Build a cohesive, user-centric web application in **forest green, charcoal, and white** using FastAPI, Jinja2, HTML/CSS/JS, Leaflet, and SSE/polling.
- **Tasks**:
  - **Landing & Role Workspace**: Branding, workflow overview, and seamless switching between Waste Generator, Manufacturer, Collector/Processor, and Admin.
  - **Waste Intake & AI Copilot**: Drag-and-drop photo + quality report upload with live AI category/property extraction and manual confirmation.
  - **Manufacturer Smart Matching**: NL/form demand entry, ranked supplier/pathway cards, cost/yield breakdown, and one-click consolidated approval.
  - **Interactive Map**: **Leaflet + OpenStreetMap** showing waste origins, processing facilities, manufacturers, and routes.
  - **Disruption Alerts & Explainable AI Drawer**: Live SSE/polling status, replacement plan approvals, and decision audit logs.
  - **QR Material Passport**: Generate scannable QR codes (`qrcode`) linking to batch origin, quantity, quality evidence, and on-site delivery acceptance.
  - **Digital Twin Sandbox**: Interactive simulator comparing conventional nearest-supplier matching vs. EcoLoopChain across calculated metrics.
- **Exit Criteria**:
  - All core user journeys (intake → matching → approval → QR passport → disruption recovery → Digital Twin) work smoothly in the browser without console/server errors.

---

## Phase 8 — Testing
- **Goal**: Verify correctness, resilience, and guardrail enforcement with at least 15 automated test cases using **Pytest**.
- **Tasks**:
  - Write unit and integration tests covering:
    1. Successful single-supplier match & transaction
    2. Multi-supplier waste consolidation
    3. Multi-stage recovery pathway (Generator → Sorting → Processing → Manufacturer)
    4. Quality report extraction & missing-verification blocking
    5. Incompatible material grade rejection
    6. Financially unviable pathway auto-rejection
    7. Duplicate inventory allocation prevention (atomic reservation)
    8. Supplier cancellation & autonomous disruption recovery
    9. Material substitution requiring human approval
    10. QR Material Passport generation & delivery acceptance
    11. Digital Twin calculated comparison (non-hardcoded)
    12. Groq API failure / rate-limit fallback
    13. ONNX vision unavailable → manual confirmation fallback
    14. Hazardous/prohibited waste rejection
    15. Audit log recording for AI decisions
  - Run full Pytest suite and fix any regressions.
- **Exit Criteria**:
  - All 15+ Pytest test cases pass with zero skipped assertions.

---

## Phase 9 — Deploy on Render
- **Goal**: Deploy the complete EcoLoopChain application on **Render's free tier** and verify live operation.
- **Tasks**:
  - Create `requirements.txt` and `render.yaml` (or Render Web Service config) with start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
  - Configure environment variables (`SUPABASE_URL`, `SUPABASE_KEY`, `GROQ_API_KEY`) in Render's dashboard.
  - Ensure pre-built vector/TF-IDF index and lightweight ONNX model fit within Render free-tier memory (512 MB RAM) and disk limits.
  - Smoke-test the live URL: landing page, waste intake, matching, QR passport, and Digital Twin.
- **Exit Criteria**:
  - Live Render URL is accessible, responsive, and passes end-to-end smoke tests using only free-tier services.
