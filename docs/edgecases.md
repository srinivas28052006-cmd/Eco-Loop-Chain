# EcoLoopChain — Edge Cases & Test Matrix

This document enumerates all edge cases across the **Offline Ingestion** and **Online Retrieval** pipelines defined in [architecture.md](file:///d:/Eco_Loop/docs/architecture.md) and [implementation.md](file:///d:/Eco_Loop/docs/implementation.md). Every edge case has a unique **Test ID** (`EC-001` through `EC-054`) for Pytest and manual verification.

---

## 1. Data Ingestion, Chunking & Indexing

| Test ID | Scenario | Expected Behavior |
| :--- | :--- | :--- |
| **EC-001** | Missing or corrupted rows in `Database of IS Solutions_v3.0.xlsx` (e.g., `NA` in `Secondary raw materials` or `Description`). | ETL skips/normalizes `NA` values without crashing; logs skipped row count. |
| **EC-002** | ReMA PDF contains scanned/image-only pages or malformed tables. | Ingestion falls back to OCR or skips unreadable pages with a warning log; never fabricates specs. |
| **EC-003** | Duplicate records across SYMBA, Cambridge, and internal CSVs. | Deduplication step removes exact/near-duplicate chunks before embedding. |
| **EC-004** | Empty or oversized text chunk (> 500 tokens). | Chunker enforces token bounds with 50-token overlap; zero empty chunks emitted. |
| **EC-005** | FastEmbed model download fails or disk space is tight on Render free tier. | System falls back to lightweight **TF-IDF** retrieval index without blocking startup. |

---

## 2. Waste Intake, Computer Vision & OCR

| Test ID | Scenario | Expected Behavior |
| :--- | :--- | :--- |
| **EC-006** | Waste photograph is blurry, dark, or shows mixed/unrecognized materials. | ONNX model returns low confidence; system routes to **manual category confirmation** (never auto-confirms). |
| **EC-007** | Uploaded image is an unsupported waste category (e.g., glass, e-waste, or hazardous). | System flags as unsupported/prohibited; blocks hazardous/radioactive/biomedical waste immediately. |
| **EC-008** | ONNX Runtime or vision model file is missing/unavailable. | Graceful fallback to manual material category selection by the Waste Generator. |
| **EC-009** | Quality report PDF is password-protected, corrupted, or non-PDF (e.g., `.exe` renamed `.pdf`). | Input sanitization rejects invalid/corrupted files safely and prompts for re-upload. |
| **EC-010** | Quality report is a scanned image PDF with no embedded text layer. | Pipeline automatically invokes **Tesseract OCR** before passing text to Groq/Ollama. |
| **EC-011** | Quality report contains conflicting units (e.g., `kg` vs `metric tons`, `%` moisture vs `ppm`). | Extraction normalizes units deterministically and flags inconsistencies for human review. |
| **EC-012** | User claims "100% pure" from a photograph alone without a quality report. | Guardrail blocks purity certification from photos; marks evidence as `self-reported` / `missing verification`. |

---

## 3. Natural Language Demand & RAG Retrieval

| Test ID | Scenario | Expected Behavior |
| :--- | :--- | :--- |
| **EC-013** | Manufacturer submits vague NL demand (e.g., *"Need some plastic"*). | System asks clarifying questions or prompts for required fields (quantity, grade, location, max price). |
| **EC-014** | Manufacturer requests a material with zero matches in the vector index. | RAG returns empty/low-similarity result; system suggests documented **alternative raw materials** or logs no-match. |
| **EC-015** | Groq API returns `429 Rate Limit` or `503 Service Unavailable`. | System automatically falls back to **local Ollama** or **deterministic rule-based matching** over the knowledge base. |
| **EC-016** | Groq returns malformed JSON or hallucinated material IDs. | Output parser rejects invalid JSON/IDs; retries once or falls back to deterministic extraction. |
| **EC-017** | Prompt injection embedded in uploaded quality report or NL demand. | Uploaded text is treated as untrusted data; system strips/escapes instructions and never executes arbitrary actions. |
| **EC-018** | Query spans multiple cities/regions. | System does not restrict to a single city; ranks by total landed cost (material + transport). |

---

## 4. Quality Validation & Material Compatibility

| Test ID | Scenario | Expected Behavior |
| :--- | :--- | :--- |
| **EC-019** | Waste batch is missing mandatory quality verification required by the manufacturer. | Quality Agent **blocks** the transaction and flags the exact missing verification fields. |
| **EC-020** | Incompatible material grades (e.g., contaminated industrial PVC matched to food-grade rPET). | Compatibility Agent rejects the match and logs the technical incompatibility reason. |
| **EC-021** | AI suggests a material substitution not yet approved by the manufacturer. | System marks substitution as `pending_human_approval`; cannot proceed to reservation without explicit approval. |
| **EC-022** | Waste batch contains hazardous, radioactive, or biomedical keywords/codes. | Hard guardrail immediately rejects registration and logs a compliance block. |

---

## 5. Multi-Stage Recovery, Consolidation & Optimization

| Test ID | Scenario | Expected Behavior |
| :--- | :--- | :--- |
| **EC-023** | Single supplier has insufficient quantity (e.g., 2 tons available vs 5 tons demanded). | Optimization Agent consolidates compatible batches from multiple suppliers to meet 5 tons. |
| **EC-024** | Combined multi-supplier batches have different quality grades. | Guardrail prevents combining incompatible grades; only compatible batches are consolidated. |
| **EC-025** | Waste cannot be directly reused; requires sorting + processing. | NetworkX finds multi-stage pathway (`Generator → Sorting → Processing → Manufacturer`). |
| **EC-026** | Processing facility has a 75% recovery yield, reducing 10 tons input to 7.5 tons usable output. | Yield calculator deducts 25% processing loss before checking if demand is fulfilled. |
| **EC-027** | Total landed cost (material + transport + processing + testing + fees) exceeds manufacturer's max budget or market price. | Optimization Agent **auto-rejects** the financially unviable pathway and logs the cost breakdown. |
| **EC-028** | No valid path exists in NetworkX transformation graph. | System reports no feasible recovery pathway rather than inventing an unsupported transformation. |
| **EC-029** | Waste availability, demand, or market price changes mid-session. | System automatically recalculates recommendations and updates ranked plans. |
| **EC-030** | OR-Tools solver times out on a large combinatorial scenario. | Solver enforces a strict time limit (e.g., 5s) and returns the best feasible solution found or greedy fallback. |

---

## 6. Transactions, Reservations & Autonomous Disruption Recovery

| Test ID | Scenario | Expected Behavior |
| :--- | :--- | :--- |
| **EC-031** | Two manufacturers attempt to reserve the same 5-ton waste batch simultaneously. | Atomic Supabase DB transaction locks/reserves inventory; second request fails gracefully with `insufficient_inventory`. |
| **EC-032** | User attempts to allocate more material than confirmed available inventory. | Hard check blocks over-allocation. |
| **EC-033** | Reservation expires or is canceled by buyer/seller before dispatch. | Automated Inventory Management releases reserved quantity back to `available`. |
| **EC-034** | Supplier cancels after plan approval but before pickup. | **Recovery Agent** detects cancellation, searches for replacement suppliers/pathways, and presents a revised plan for **renewed human approval**. |
| **EC-035** | Replacement suppliers are also unavailable after cancellation. | System notifies manufacturer of unfulfilled gap and logs disruption recovery failure. |
| **EC-036** | Material batch is rejected at manufacturer receiving dock due to quality failure. | Transaction marked `rejected`; Recovery Agent triggers replacement search; material is **not** counted as recovered. |
| **EC-037** | Transaction is auto-matched but buyer/seller has not clicked Approve. | System halts at `pending_approval`; no financial commitment or dispatch occurs. |

---

## 7. QR Material Passport & Delivery Acceptance

| Test ID | Scenario | Expected Behavior |
| :--- | :--- | :--- |
| **EC-038** | QR code is scanned for a valid, in-transit batch. | Passport page displays unique batch ID, origin, quantity, quality evidence status, and handover history. |
| **EC-039** | QR code is scanned with an invalid, tampered, or non-existent batch ID. | System returns a clean `404 / Invalid Passport` page without exposing internal stack traces. |
| **EC-040** | Delivery is marked "in transit" but not yet accepted by manufacturer. | Dashboard metrics do **not** count the material as recovered until confirmed acceptance. |
| **EC-041** | Collector/Processor updates handover status out of order (e.g., `delivered` before `picked_up`). | State machine enforces valid lifecycle transitions and rejects out-of-order updates. |

---

## 8. Guardrails, Security & Free-Tier Limits

| Test ID | Scenario | Expected Behavior |
| :--- | :--- | :--- |
| **EC-042** | `.env` is missing `GROQ_API_KEY` or `SUPABASE_KEY`. | App logs a clear startup warning; runs in deterministic/local fallback mode if possible without leaking secrets. |
| **EC-043** | Supabase free-tier connection temporarily drops. | API returns graceful `503` with retry guidance; no unhandled exceptions. |
| **EC-044** | LLM attempts to compute total cost or inventory math. | Architecture enforces deterministic Python/OR-Tools for all math; LLM outputs are never used for financial/inventory arithmetic. |
| **EC-045** | Render free-tier memory approaches 512 MB RAM limit. | Pre-built lightweight index (`bge-small-en-v1.5` or TF-IDF) and lazy-loaded ONNX session stay within memory bounds. |
| **EC-046** | Render free-tier cold start after 15 minutes of inactivity. | App boots and loads persisted index within acceptable startup time (< 30s). |

---

## 9. Digital Twin Simulation & UI

| Test ID | Scenario | Expected Behavior |
| :--- | :--- | :--- |
| **EC-047** | User runs Digital Twin with 0% waste availability or 0 demand. | Simulation computes `0` recovery / `0` fulfillment cleanly without division-by-zero errors. |
| **EC-048** | User simulates 100% supplier cancellation + 50% transport cost spike. | EcoLoopChain and Conventional baseline both recalculate dynamically; no hardcoded percentages. |
| **EC-049** | SSE connection drops in the browser during live AI processing. | Frontend automatically falls back to polling `/status` endpoint. |
| **EC-050** | Leaflet map fails to load OpenStreetMap tiles (offline/firewall). | Map container degrades gracefully; tabular logistics & distance data remain visible. |
| **EC-051** | Mobile/tablet viewport used by Waste Collector on-site. | Responsive forest green/charcoal/white UI adapts cleanly for QR scanning and handover updates. |
| **EC-052** | Admin inspects AI Decision Log for a rejected transaction. | Audit drawer displays exact quality/cost/compatibility reasons and knowledge-base references. |
| **EC-053** | Zero confirmed transactions in database on fresh deploy. | Dashboard displays `0` metrics from actual DB records—never fabricated/hardcoded numbers. |
| **EC-054** | User submits duplicate form clicks on "Approve Transaction". | Idempotency / atomic DB lock prevents duplicate reservations or double-counting. |
