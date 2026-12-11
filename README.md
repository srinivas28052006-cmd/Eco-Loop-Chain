# EcoLoopChain

AI-powered industrial waste-to-resource recovery web app: FastAPI · FastEmbed (BAAI/bge-small-en-v1.5) · Supabase Postgres · Groq (openai/gpt-oss-20b) · NetworkX · OR-Tools · Digital Twin. Every tool used is free or free-tier.

## Run locally (5 minutes)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # add GROQ_API_KEY (optional), DATABASE_URL (optional)
uvicorn app.main:app --reload
```
Open http://localhost:8000 and pick a workspace. With no keys the app runs on SQLite and deterministic fallbacks, so every flow still works.

```bash
pytest -q          # 18 acceptance tests, run fully offline
```

## Connect the free-tier services

| Service | What to do | Env var |
|---|---|---|
| **Groq** | Create a key at console.groq.com | `GROQ_API_KEY` |
| **Supabase** | Create a project, then Project Settings → Database → Connection string → *Session pooler* URI. Optionally run `Data/supabase/schema.sql` in the SQL editor (the app also creates tables and seeds them on first start). | `DATABASE_URL` |
| **Supabase pgvector** (optional) | `python ingestion/embed_and_store.py` uploads the 544 knowledge chunks | `SUPABASE_URL`, `SUPABASE_KEY` |
| **Vision model** | Open `notebooks/train_waste_classifier.ipynb` in Google Colab (free T4), upload `Data/dataset-resized.zip`, run all cells, then put `waste_classifier.onnx` and `waste_labels.json` into `models/` | — |

## Deploy on Render (free)
1. Push this folder to a GitHub repo (`.env` is git-ignored).
2. Render → New → Blueprint → select the repo (uses `render.yaml` + `Dockerfile`, which installs Tesseract OCR).
3. Set `DATABASE_URL` (Supabase, so data survives restarts), `GROQ_API_KEY`, and `BASE_URL` (your Render URL, used inside QR codes).

## Project layout
```
app/
  main.py               FastAPI app factory, startup (DB init + seed, KB warm-up)
  config.py             env settings and cost-model assumptions
  db.py                 SQLite / Supabase Postgres layer, audit log
  routers/api.py        JSON API (see below)
  routers/pages.py      HTML pages (Jinja2)
  services/
    graph.py            NetworkX material transformation graph (multi-stage pathways, yields)
    engine.py           quality gate, candidate search, OR-Tools MILP, cost/yield, plan options
    workflow.py         intake, demand, matching, approvals, atomic reservation, recovery, passports, stats
    twin.py             digital twin: conventional vs EcoLoop on the same simulated scenario
    knowledge.py        RAG copilot over Data/supabase (FastEmbed, TF-IDF fallback) + guardrails
    nlp.py              natural-language demand parsing (Groq JSON + regex fallback)
    documents.py        quality-report extraction (pdfplumber / Tesseract + Groq + regex fallback)
    vision.py           ONNX waste-photo classifier with manual-confirmation fallback
    llm.py              Groq client with fallback model and failure tracking
    events.py           Server-Sent Events for live alerts
templates/, static/     UI (forest green / charcoal / white), Leaflet + Chart.js vendored locally
agents/, retrieval/, ingestion/   your original pipeline (paths fixed to Data/)
Data/seed/              11 synthetic internal datasets (scripts/generate_seed_data.py)
tests/                  18 Pytest acceptance tests
```

## Pages
| URL | Who | What |
|---|---|---|
| `/` | everyone | value proposition, interactive 13-step walkthrough, role picker, live KPIs |
| `/generator` | waste generator | photo → AI category, report → extracted properties, confirm & publish, inventory, offers to approve |
| `/manufacturer` | manufacturer | plain-English demand → parsed form → ranked plans with cost/yield, pathways, route map, "Why this plan?" drawer, approval |
| `/collector` | collector/processor | pickups list + map, dispatch, processing network |
| `/approvals` | all | human-in-the-loop queue, replacement plans, live activity feed |
| `/plans/{id}` | all | plan detail, route map, QR passports, audit trail |
| `/passport/{id}` | drivers / receiving | mobile QR passport: origin, quantity, evidence, history, accept/reject |
| `/map` | all | Leaflet + OpenStreetMap logistics view with layers |
| `/twin` | all | scenario sliders and calculated comparison |
| `/copilot` | all | cited RAG answers over SYMBA / ReMA / CPCB |
| `/admin` | admin | KPIs, AI & automation audit log, health and fallbacks, disruption drill, transactions |

## API (all JSON, under `/api`)
`GET health` · `POST session` · `GET meta` · `POST intake/classify` · `POST intake/extract` · `POST/GET batches` · `GET batches/{id}` · `POST batches/{id}/cancel` · `POST demands/parse` · `POST/GET demands` · `POST demands/{id}/match` · `GET plans` · `GET plans/{id}` · `POST plans/{id}/approve` · `GET graph` · `GET pathways` · `GET passports` · `GET passports/{id}` · `GET passports/{id}/qr.png` · `POST passports/{id}/{dispatch|accept|reject}` · `POST rag/ask` · `POST twin/run` · `GET events` (SSE) · `GET events/recent` · `GET audit` · `GET stats` · `GET transactions` · `GET map`. Interactive docs: `/docs`.

## Assumptions, simulated data and known limitations
- All factories, manufacturers, facilities, inventory, prices, quality reports and past transactions are **synthetic** (`is_synthetic = true`), placed at real Karnataka / Tamil Nadu industrial hubs. Quality thresholds reference ReMA/ISRI 2026 and SYMBA but the numbers are demo values.
- Cost model: material price + processing cost per stage + road transport (`haversine × 1.25`, ₹6 per t·km) + ₹2,500 fixed pickup. CO₂e avoided uses fixed per-category factors (Plastic 1.5, Metal 4.0, Textile 3.0, Paper 0.9, Wood 0.4 t/t).
- LLMs only extract and explain. Every price, yield, quantity, reservation and graph search is deterministic Python / OR-Tools.
- The vision model is not included yet (train it with the notebook). Until then category selection is manual. Wood is not in TrashNet/RealWaste, so wood photos always need manual confirmation.
- Without internet access to Hugging Face, the copilot falls back to TF-IDF retrieval, which is weaker than FastEmbed.
- The Cambridge IS dataset mentioned in the docs is not included.
- Roles use a demo session cookie (no passwords). Add Supabase Auth before real use.
- On Render's free tier the local SQLite file is wiped on redeploy; use Supabase via `DATABASE_URL` for persistence.
