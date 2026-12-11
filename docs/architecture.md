# EcoLoopChain — System Architecture

## 1. High-Level Architecture Overview

EcoLoopChain is split into two primary pipelines:
1. **Offline Ingestion Pipeline**: Prepares, normalizes, embeds, and indexes public industrial symbiosis datasets, material quality standards, transformation rules, and pretrained vision models into local/free-tier storage.
2. **Online Retrieval & Recovery Pipeline**: Serves real-time user workflows (waste intake, natural-language demand, RAG-based matching, graph-based multi-stage recovery planning, OR-Tools economic optimization, autonomous disruption recovery, QR material passports, and Digital Twin simulation).

```mermaid
flowchart LR
    subgraph OFFLINE["Offline Ingestion Pipeline"]
        D1["Public Datasets<br/>SYMBA, Cambridge, ReMA,<br/>CPCB, RealWaste, TrashNet"] --> P1["ETL & Normalization<br/>Pandas / NumPy"]
        P1 --> P2["Embedding & Indexing<br/>FastEmbed bge-small-en-v1.5<br/>or TF-IDF"]
        P1 --> P3["Knowledge Graph & Rules<br/>NetworkX Transformation Rules"]
        P2 --> VS["Vector / Retrieval Index"]
        P3 --> KB["Structured Knowledge Base<br/>Supabase / Local Store"]
    end

    subgraph ONLINE["Online Retrieval & Recovery Pipeline"]
        U["Users<br/>Generators, Manufacturers,<br/>Collectors, Processors, Admin"] --> API["FastAPI Backend<br/>Jinja2 + HTML/CSS/JS + SSE"]
        API --> AGENTS["Lightweight Python<br/>Multi-Agent Workflow"]
        AGENTS --> VS
        AGENTS --> KB
        AGENTS --> OPT["Deterministic Engines<br/>NetworkX + OR-Tools"]
        AGENTS --> LLM["Groq Free Tier<br/>or Local Ollama Fallback"]
        AGENTS --> CV["ONNX Runtime<br/>Waste Vision + Tesseract OCR"]
        OPT --> DB["Supabase PostgreSQL<br/>Inventory, Reservations, Passports"]
    end
```

---

## 2. Offline Ingestion Pipeline

The offline pipeline runs prior to live traffic (or as a scheduled batch job) to build a verified, queryable foundation without incurring runtime API costs.

### 2.1 Ingestion Flow
```mermaid
flowchart TD
    S1["SYMBA IS Solutions v3.0<br/>1,949+ Symbiosis Records"] --> CLEAN["Data Cleaning & Schema Mapping<br/>Pandas + NumPy"]
    S2["Cambridge IS Dataset<br/>Documented Reuse Cases"] --> CLEAN
    S3["ReMA Specifications<br/>Material Quality Standards"] --> CLEAN
    S4["CPCB Data<br/>Waste & Recycling Stats"] --> CLEAN
    S5["Internal Seed CSVs<br/>factories, manufacturers,<br/>compatibility, transformation rules"] --> CLEAN

    CLEAN --> SPLIT{"Target Store"}
    SPLIT -->|"Text & Case Descriptions"| EMB["FastEmbed<br/>BAAI/bge-small-en-v1.5<br/>or TF-IDF Vectorizer"]
    SPLIT -->|"Entities, Prices, Standards"| SUPA["Supabase Tables<br/>quality_standards, market_prices,<br/>processing_facilities"]
    SPLIT -->|"Material Pathways"| GRAPH["NetworkX Graph<br/>Material Transformation Rules"]

    EMB --> IDX["Persisted Retrieval Index"]
```

### 2.2 Offline Artifacts
- **Vector / TF-IDF Index**: Embedded chunks of SYMBA IS solutions (including MCDA readiness weights: SymRL 28%, ERL 22%, ORL 18%, LRL 18%, SRL 14%), Cambridge reuse cases, and ReMA specifications.
- **Transformation Graph**: NetworkX directed graph encoding valid `Waste → Sorting → Processing → Secondary Raw Material` transitions and documented/simulated recovery yields.
- **Pretrained Vision Model**: Exported ONNX waste classification model covering MVP categories (`Plastic`, `Metal`, `Textile`, `Paper and cardboard`, `Wood`), with manual confirmation fallback.

---

## 3. Online Retrieval & Recovery Pipeline

The online pipeline handles live user interactions, combining AI discovery with deterministic validation, optimization, and human-in-the-loop approvals.

### 3.1 Waste Intake & Document Intelligence
```mermaid
flowchart LR
    WG["Waste Generator<br/>Uploads Photo + Quality Report"] --> CV["ONNX Runtime<br/>Category Prediction"]
    WG --> OCR["Tesseract / PDF Text<br/>Report Extraction"]
    CV --> MAT["Material Agent<br/>Structured Profile"]
    OCR --> LLM["Groq / Ollama<br/>Property Extraction"]
    LLM --> MAT
    MAT --> CONF{"Confidence &<br/>Verification Check"}
    CONF -->|"Uncertain / Missing"| MAN["Manual Confirmation<br/>by User"]
    CONF -->|"Verified"| INV["Supabase Inventory<br/>Available Batch"]
```

### 3.2 Demand Matching, RAG & Multi-Stage Recovery
```mermaid
flowchart TD
    MFG["Manufacturer<br/>NL or Structured Demand"] --> COMP["Compatibility Agent<br/>RAG over Retrieval Index"]
    COMP --> QUAL["Quality Agent<br/>Compare vs quality_standards"]
    QUAL -->|"Pass / Conditional"| PATH["NetworkX Graph Search<br/>Direct & Multi-Stage Pathways"]
    QUAL -->|"Missing Mandatory Proof"| BLOCK["Block Transaction<br/>Flag Missing Verification"]
    PATH --> OPT["Optimization Agent<br/>Google OR-Tools"]
    OPT -->|"Single or Multi-Supplier<br/>Consolidation"| COST["Yield & Cost Calculator<br/>Material + Transport + Processing"]
    COST -->|"Economically Viable"| REC["Explainable Recommendation<br/>Decision Log + References"]
    COST -->|"Unviable"| REJ["Auto-Reject<br/>Log Reason"]
    REC --> APPROVE{"Human Approval<br/>Buyer & Seller"}
    APPROVE -->|"Approved"| RES["Atomic DB Reservation<br/>+ QR Material Passport"]
```

---

## 4. Multi-Agent & Autonomous Disruption Recovery

EcoLoopChain uses a lightweight Python multi-agent workflow where **LLMs never perform math or database integrity operations**—all calculations, reservations, and graph traversals are deterministic.

```mermaid
sequenceDiagram
    participant U as "User / Trigger"
    participant P as "Planner Agent"
    participant Q as "Quality Agent"
    participant C as "Compatibility Agent"
    participant O as "Optimization Agent"
    participant R as "Recovery Agent"
    participant DB as "Supabase DB"

    U->>P: "New Demand or Cancellation Event"
    alt "Normal Matching"
        P->>C: "Retrieve Reuse Cases & Substitutes (RAG)"
        C-->>P: "Candidate Materials + References"
        P->>Q: "Validate Quality Evidence"
        Q-->>P: "Verified / Flagged Batches"
        P->>O: "Optimize Allocation, Yield & Cost (OR-Tools)"
        O-->>P: "Ranked Consolidated Plan"
        P-->>U: "Present Explainable Plan for Approval"
    else "Supplier Cancellation / Shortage"
        DB-->>R: "Disruption Detected"
        R->>C: "Find Replacement Suppliers / Pathways"
        R->>O: "Re-optimize Remaining Demand"
        O-->>R: "Revised Recovery Plan"
        R-->>U: "Request Renewed Human Approval"
    end
```

---

## 5. Digital Twin & Fallback Architecture

- **Digital Twin Sandbox**: Runs identical simulated inputs (supply changes, demand spikes, cancellations, quality rejections, transport cost hikes, yield changes) through both:
  1. *Conventional Baseline*: Nearest-compatible-supplier matching.
  2. *EcoLoopChain Engine*: RAG + NetworkX + OR-Tools + Disruption Recovery.
  All metrics (demand fulfillment, total procurement cost, usable recovery, unfulfilled demand, invalid transaction prevention, disruption recovery time) are computed dynamically.
- **Resilience & Free-Tier Fallbacks**:
  - If **Groq** is unavailable or rate-limited, the system falls back to **local Ollama** or deterministic rule-based matching over the validated knowledge base.
  - If the **ONNX vision model** is uncertain or unavailable, users confirm the material category manually.
  - All API keys and credentials are stored in `.env` files; uploaded documents are treated as untrusted input.
