# EcoLoopChain — Intelligent Industrial Waste-to-Resource Recovery System

## 1. Overview & Core Objective

Industries generate large quantities of reusable waste daily while other industries purchase similar materials for manufacturing. Due to disconnected industrial networks, inconsistent material quality, fluctuating waste availability, transportation expenses, and a lack of intelligent coordination, valuable materials are frequently discarded instead of reused.

**EcoLoopChain** is an AI-powered web application that automatically identifies industrial waste, discovers potential reuse opportunities, evaluates material compatibility, consolidates waste from multiple suppliers, and optimizes recovery costs.

Unlike a conventional waste marketplace, EcoLoopChain determines:
- **What** can be reused
- **Who** can reuse it
- **How** it should be processed (including multi-stage recovery pathways)
- **Whether** the transaction is economically beneficial

AI discovers what materials can potentially be reused and where; automation determines how compatible materials can be collected, processed, allocated, and delivered economically; human verification ensures final industrial transactions remain trustworthy and technically appropriate.

---

## 2. Users & Roles

- **Waste Generators**: Factories and industries producing reusable waste.
- **Manufacturers**: Industries requiring affordable and compatible raw materials.
- **Waste Collectors**: Individuals collecting and supplying recyclable materials.
- **Processing Facilities**: Industries that sort, clean, or transform waste into usable materials.
- **Administrators**: Monitor transactions, verification records, and AI automation activities.

---

## 3. Data Sources & Datasets

Real-time inventory, demand, and transaction data must originate from the application. Synthetic data must be clearly labeled and never presented as actual industrial activity.

### 3.1 Public Datasets
- **Cambridge Industrial Symbiosis Dataset** — Documented industrial material reuse opportunities ([repository.cam.ac.uk](https://www.repository.cam.ac.uk/items/9d6fc244-33f4-4db8-bb5f-024113e5a2f1)).
- **RealWaste Dataset** — Waste image classification (`Data/realwaste.zip`, [UCI ML Repository](https://archive.ics.uci.edu/dataset/908/realwaste)).
- **TrashNet Dataset** — Additional waste classification images (`Data/dataset-resized.zip`, [GitHub](https://github.com/garythung/trashnet)).
- **ReMA Specifications** — Material quality references (`Data/2026-January-ReMA_ISRI_Specifications.pdf`, [isrispecs.org](https://www.isrispecs.org/)).
- **CPCB Data** — Indian waste generation and recycling statistics ([cpcb.nic.in](https://cpcb.nic.in/inventory/)).
- **SYMBA Database of IS Solutions v3.0** (`Data/Database of IS Solutions_v3.0.xlsx`) — Horizon Europe SYMBA project (GA N° 101135562) dataset of 1,949+ Industrial Symbiosis (IS) solutions compiled under the REAL methodology.
  - **Sheet 1 (`Information about the Dataset`)**: Documents the SYMBA project, REAL methodology (classifying IS solutions into *platforms*, *approaches*, and *methodologies*), and the Multicriteria Decision Analysis (MCDA) readiness weighting factors:
    - Symbiosis Readiness Levels (SymRL): **28%**
    - Environmental Readiness Levels (ERL): **22%**
    - Organisational Readiness Level (ORL): **18%**
    - Legal & Ethical Readiness Level (LRL): **18%**
    - Societal Readiness Level (SRL): **14%**
  - **Sheet 2 (`Database IS Solutions`)**: 1,950 rows (header + 1,949 records) with columns:
    `Category`, `IS Solution`, `Type of project`, `EU/ National / Local level`, `Country`, `Region`, `Date`, `Secondary raw materials`, `Waste`, `Renewable Energy`, `Residual Heat`, `Gas emissions`, `Emissions to soil *`, `Water/Wastewater Emissions`, `Biological Feedstocks`, `Agri-food`, `Metals`, `Plastics/Bioplastics`, `Textiles`, `Industrial Sector`, `Description`, `Reference`, `Single Score`.

### 3.2 Internal Datasets (Application / Synthetic)
- `factories.csv`
- `manufacturers.csv`
- `waste_inventory.csv`
- `manufacturer_demand.csv`
- `material_compatibility.csv`
- `quality_standards.csv`
- `quality_reports.csv`
- `market_prices.csv`
- `processing_facilities.csv`
- `material_transformation_rules.csv`
- `transactions.csv`

---

## 4. Functional Requirements

### 4.1 Must Do
1. Allow waste generators to upload waste photographs, available quantity, location, expected selling price, and material quality reports.
2. Use AI to identify probable waste category and generate structured material information.
3. Allow manufacturers to submit raw material requirements using natural language or structured forms.
4. Use AI-powered document intelligence to extract material properties from uploaded quality reports.
5. Automatically compare material properties against manufacturer-specific quality requirements.
6. Use RAG-based material intelligence to discover documented industrial reuse opportunities and potential buyers.
7. Automatically match waste generators with manufacturers based on material compatibility, quality, quantity, location, and economic feasibility.
8. Automatically consolidate compatible materials from multiple suppliers when a single supplier cannot fulfill demand.
9. Discover alternative raw materials when the requested material is unavailable, subject to documented technical compatibility and manufacturer approval.
10. Discover multi-stage recovery pathways when waste cannot be directly reused (e.g., `Waste Generator → Sorting Facility → Processing Facility → Manufacturer`).
11. Calculate usable material quantity after processing losses using documented or explicitly simulated recovery yields.
12. Calculate total transaction cost (material price, transportation, processing, testing, and applicable fees).
13. Automatically reject financially unviable or technically incompatible recovery opportunities.
14. Automatically recalculate recommendations when waste availability, manufacturer demand, or material prices change.
15. Implement autonomous disruption recovery: if a supplier cancels or inventory becomes insufficient, automatically search for replacement suppliers and generate a revised recovery plan.
16. Require human approval before finalizing transactions, material substitutions, and shipment dispatch.
17. Prevent duplicate material allocation using database transactions and inventory reservations.
18. Generate QR-based digital material passports containing material origin, quantity, quality evidence, transaction details, and handover history.
19. Maintain transaction tracking from material registration to final manufacturer acceptance.
20. Generate actual dashboard metrics using application records rather than fabricated values.
21. Include an Industrial Digital Twin simulation comparing conventional waste matching with EcoLoopChain's intelligent recovery approach using identical simulated inputs.
22. Maintain understandable AI decision logs showing why a material, manufacturer, or recovery pathway was recommended or rejected.

### 4.2 Must Not Do
- No paid AI tools, paid APIs, or paid datasets.
- No compulsory paid hosting.
- No blockchain implementation in the MVP.
- No expensive IoT equipment.
- No unauthorized industrial data collection.
- No hazardous, radioactive, or biomedical waste transactions.
- No false claims of chemical purity detection from photographs.
- No invented market prices, quality measurements, or environmental statistics.
- No automatic financial commitments without human approval.
- No requirement for waste prediction to complete a transaction.
- No restriction to a single city.
- No unnecessary AI chatbot disconnected from the core workflow.

---

## 5. AI & Automation Architecture

### 5.1 Artificial Intelligence Modules
1. **AI Material Intelligence**: Pretrained computer vision model for waste category identification + NLP extraction from natural language descriptions. Supported MVP categories: `Plastic`, `Metal`, `Textile`, `Paper and cardboard`, `Wood`. Unsupported/uncertain classifications go to manual confirmation.
2. **AI Document Intelligence**: OCR + LLM extraction of material properties from quality reports; flags missing info, inconsistent measurements, and unverified claims. AI must not independently certify chemical composition or purity.
3. **RAG-Based Industrial Compatibility**: Retrieves relevant industrial reuse cases from a curated knowledge base with supporting references.
4. **Intelligent Material Substitution**: Discovers alternative raw materials for manufacturer applications, subject to technical validation and human approval.
5. **AI Recovery Planning**: Discovers direct and multi-stage recovery pathways using documented material transformation rules, combining AI suggestions with graph-based search and deterministic validation.
6. **AI Decision Explanation**: Explains why a supplier or pathway was selected, rejected, or ranked lower (quality requirements, quantities, cost calculations, evidence limitations).

### 5.2 Automation Modules
1. **Automated Quality Validation**: Compares material evidence with manufacturer requirements and flags missing verification.
2. **Automated Supplier Matching**: Triggers whenever new waste inventory or manufacturer demand is registered.
3. **Automated Waste Consolidation**: Combines compatible waste batches from multiple suppliers.
4. **Automated Economic Optimization**: Calculates costs, usable yield, and expected savings before recommending a transaction.
5. **Automated Logistics Planning**: Recommends economical pickup and delivery arrangements using location and transportation data.
6. **Autonomous Disruption Recovery**: Detects cancellations, shortages, and rejected batches; generates revised recovery plans for approval.
7. **Automated Inventory Management**: Reserves quantities, prevents duplicate allocation, releases expired/canceled reservations.
8. **Automated Material Tracking**: Generates material passports and updates transaction lifecycle records.
9. **Automated Reporting**: Calculates recovery, fulfillment, savings, and transaction stats from confirmed records.

### 5.3 Multi-Agent System (Lightweight Python Workflow)
- **Planner Agent**: Coordinates the complete recovery process.
- **Material Agent**: Identifies materials and extracts technical information.
- **Quality Agent**: Validates material evidence against buyer requirements.
- **Compatibility Agent**: Discovers reuse applications and alternative materials.
- **Optimization Agent**: Calculates allocation, usable yield, and transaction costs.
- **Recovery Agent**: Handles supplier cancellations and alternative recovery pathways.

*Rule*: Agents exchange structured data and use authorized application functions. Do not use an LLM for calculations or database integrity operations that can be handled reliably by deterministic algorithms.

---

## 6. Website Workflow & UI Specifications

### 6.1 End-to-End Workflow
1. Factory registers available industrial waste.
2. AI identifies probable material category.
3. AI extracts information from quality reports.
4. Manufacturer submits raw material requirements.
5. AI discovers compatible materials and recovery opportunities.
6. Automation checks quality requirements and inventory.
7. Optimization engine selects suitable suppliers (combining multiple if needed).
8. System calculates processing yield and total recovery costs.
9. System presents an explainable recovery recommendation.
10. Buyer and seller approve the transaction.
11. System reserves inventory and generates a QR material passport.
12. Material is transported and accepted by the manufacturer.
13. Recovery statistics and transaction records are updated.
*(If the original plan fails, the system automatically generates an alternative plan and requests renewed approval.)*

### 6.2 Application Experience & User-Centric Design (Beyond Dashboards)
Rather than isolated admin dashboards, EcoLoopChain is designed as a cohesive, task-driven web application tailored to how industrial users actually work:
- **Theme & Navigation**: Clean, responsive interface in **forest green, charcoal, and white** with role-aware navigation, quick-action flows, and real-time status updates (SSE/polling).
- **Interactive Onboarding & Role Workspace**: Landing page with EcoLoopChain branding, clear value proposition, interactive recovery workflow walkthrough, and seamless role switching (Waste Generator, Manufacturer, Collector/Processor, Admin).
- **Guided Waste Intake & AI Copilot**: Drag-and-drop photo + quality report upload with instant AI category prediction, OCR property extraction, confidence indicators, and manual override/confirmation.
- **Natural-Language Demand & Smart Matching**: Manufacturers can type plain-English material needs (e.g., *"Need 5 tons of food-grade rPET pellets within 150 km"*), view ranked supplier/pathway cards, inspect compatibility & cost breakdowns, and approve consolidated multi-supplier plans in one click.
- **Interactive Map & Logistics View**: Leaflet + OpenStreetMap view showing waste origins, processing facilities, manufacturer destinations, and optimized pickup/delivery routes.
- **Human-in-the-Loop Approval & Disruption Alerts**: Clear approval checkpoints for transactions, material substitutions, and shipment dispatch—plus instant, actionable replacement plans when a supplier cancels or stock drops.
- **QR Material Passport & Mobile Handover**: Scannable QR passport page for drivers, collectors, and factory receiving teams to verify origin, quantity, quality evidence, and confirm delivery acceptance on-site.
- **Explainable AI & Audit Drawer**: Transparent decision cards showing *why* a match, substitution, or recovery pathway was recommended or rejected (costs, yields, quality gaps, and knowledge-base references).
- **Digital Twin Sandbox**: Interactive scenario simulator where users can tweak supply, demand, cancellations, quality rejections, and transport costs to see live calculated comparisons against conventional matching.

### 6.3 Core Role Views
- **Waste Generator**: Upload waste, AI material identification, quality report upload, available inventory, recommended buyers, offers and transactions.
- **Manufacturer**: Create material requirements (NL or form), AI supplier recommendations, compatibility results, alternative raw material suggestions, consolidated shipment plans, economic feasibility analysis, transaction approval.
- **Collector & Processing**: Register available materials, view pickup opportunities on map/list, manage processing capabilities, update transaction and handover status.
- **AI & Automation**: Live AI processing status, material assessment, quality validation, recovery pathway visualization, supplier allocation, cost/yield calculations, disruption recovery recommendations, AI decision explanations, human approval checkpoints.
- **Digital Twin**: Simulate industrial scenarios, adjust waste quantities/demand, simulate cancellations/quality failures, compare conventional vs. intelligent recovery, display calculated metrics.
- **Material Passport**: Unique batch ID, QR code, material origin, quantity, quality evidence status, transaction history, delivery acceptance.

---

## 7. Industrial Digital Twin Simulation

A simplified virtual industrial ecosystem (waste generators, manufacturers, processing facilities, collectors) allowing users to simulate:
- Changes in waste availability
- Sudden increases in manufacturer demand
- Supplier cancellations
- Material quality rejection
- Transportation cost increases
- Processing yield changes

Compares **conventional nearest-compatible-supplier matching** against **EcoLoopChain's optimized recovery workflow** across:
- Demand fulfillment
- Total procurement cost
- Usable material recovery
- Unfulfilled demand
- Invalid transaction prevention
- Disruption recovery time

*Rule*: All results must be calculated from the simulation—never hardcoded or invented.

---

## 8. Guardrails & Compliance

- Clearly distinguish AI-estimated, simulated, self-reported, and independently verified data.
- Never treat AI classification confidence as material purity.
- Never recommend unsupported material transformations as established facts.
- Never combine incompatible material grades.
- Never allocate more material than confirmed available inventory.
- Never ignore processing losses when calculating usable quantities.
- Block transactions with missing mandatory quality verification.
- Require human confirmation for material substitutions.
- Treat uploaded documents and user inputs as untrusted content.
- Protect application credentials and confidential industrial information; store API keys in `.env` files.
- Maintain audit records for AI recommendations and automated decisions.
- Provide manual fallback when AI services are unavailable.
- Count material as successfully recovered only after confirmed acceptance.
- Use documented emission factors if environmental impact estimation is implemented.

---

## 9. Technical Stack & Constraints (Free & Open-Source Only)

| Layer | Technology |
| :--- | :--- |
| **Programming** | Python 3.11 |
| **Frontend** | HTML, CSS, JavaScript, Jinja2 |
| **Backend** | FastAPI |
| **Database** | Supabase |
| **LLM** | Groq free tier (supported model); optional local Ollama (lightweight quantized model) |
| **RAG & Embeddings** | FastEmbed (`BAAI/bge-small-en-v1.5`) or lightweight TF-IDF retrieval |
| **Computer Vision** | Pretrained ONNX waste classification model + ONNX Runtime |
| **Image Processing** | Pillow, OpenCV |
| **OCR** | Tesseract or direct text extraction from text-based PDFs |
| **Graph Planning** | NetworkX |
| **Optimization** | Google OR-Tools |
| **Data Processing** | Pandas, NumPy |
| **Maps** | Leaflet + OpenStreetMap |
| **QR Generation** | Python `qrcode` |
| **Live Updates** | Server-Sent Events (SSE) or polling |
| **Testing** | Pytest |
| **Version Control & Hosting** | Git, GitHub, Render free tier |

*Fallbacks*:
- Do not train large AI models from scratch during the hackathon.
- If a suitable pretrained ONNX waste classification model is unavailable, use manual material confirmation and prioritize RAG and document intelligence.
- If Groq is unavailable or quota is exhausted, preserve core functionality using the validated material knowledge base and deterministic matching rules.

---

## 10. Hackathon Phases

- **Phase 0 — Setup (0–2h)**: Initialize repository, environment, database, and datasets.
- **Phase 1 — Core Website (2–5h)**: Build waste generator and manufacturer dashboards, registration forms, and inventory management.
- **Phase 2 — AI Integration (5–8h)**: Implement NLU, document extraction, material intelligence, and RAG.
- **Phase 3 — Quality & Matching Engine (8–11h)**: Implement compatibility validation, supplier matching, and material consolidation.
- **Phase 4 — Optimization & Recovery Planning (11–14h)**: Implement processing pathways, usable material yield, and economic optimization.
- **Phase 5 — Autonomous Disruption Recovery (14–16h)**: Implement supplier cancellation, replacement matching, and revised recovery recommendations.
- **Phase 6 — Transactions & Material Passport (16–18h)**: Implement human approvals, inventory reservations, transaction tracking, and QR generation.
- **Phase 7 — Digital Twin & Analytics (18–20h)**: Build simplified simulation and calculate comparative performance metrics.
- **Phase 8 — Testing & UI Refinement (20–23h)**: Test successful transactions, quality failures, shortages, cancellations, incompatible materials, and AI service failures.
- **Phase 9 — Final Demonstration (23–24h)**: Prepare project documentation, demonstration scenarios, and presentation.

---

## 11. Monetization & Definition of Done

### Monetization (No actual payment processing required for hackathon)
- Commission on successful material exchanges
- Manufacturer procurement intelligence subscriptions
- Logistics coordination fees
- Material quality verification partnerships
- Enterprise industrial sustainability analytics

### Done When
- Complete working web application runs locally.
- AI actively participates in material understanding, document extraction, and reuse discovery.
- Automation handles quality checking, supplier matching, consolidation, and economic optimization.
- At least one validated multi-stage recovery pathway works.
- Supplier cancellation triggers an automatic replacement recommendation.
- Incompatible materials and duplicate inventory allocations are prevented.
- Human approval is required before transaction confirmation.
- QR-based material passports function correctly.
- At least 15 defined test cases pass.
- AI decisions and automation actions are visible in the dashboard.
- Core application functionality remains available during AI service failures.
- Simulation results are calculated rather than hardcoded.
- No paid tools or APIs are required.
- All assumptions, simulated data, and known limitations are documented.
