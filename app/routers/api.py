import io
import time

import qrcode
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from app import config
from app.db import loads, new_id
from app.services import documents, events, llm, nlp, twin, vision
from app.services.workflow import WorkflowError

router = APIRouter(prefix="/api")
MAX_UPLOAD = 8 * 1024 * 1024


def wf(req: Request):
    return req.app.state.wf


def db(req: Request):
    return req.app.state.db


def actor(req: Request) -> str:
    role = req.cookies.get("role", "guest")
    org = req.cookies.get("org_id", "")
    return f"{role}:{org}" if org else role


# ------------------------------------------------------------------ models
class SessionIn(BaseModel):
    role: str
    org_id: str | None = None


class ReportIn(BaseModel):
    lab: str | None = None
    contamination_pct: float | None = None
    moisture_pct: float | None = None
    report_date: str | None = None
    extracted_by: str | None = None
    text_preview: str | None = None


class BatchIn(BaseModel):
    factory_id: str
    material: str
    quantity_t: float = Field(gt=0, le=10000)
    contamination_pct: float | None = Field(default=None, ge=0, le=100)
    moisture_pct: float | None = Field(default=None, ge=0, le=100)
    verification_status: str = "self-reported"
    price_inr_per_t: float | None = Field(default=None, gt=0)
    description: str | None = None
    image_path: str | None = None
    ai_category: str | None = None
    ai_confidence: float | None = None
    category_confirmed: bool = False
    report: ReportIn | None = None


class DemandText(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class DemandIn(BaseModel):
    manufacturer_id: str
    material: str
    quantity_t: float = Field(gt=0, le=10000)
    max_distance_km: float | None = Field(default=None, gt=0)
    max_price_inr_per_t: float | None = Field(default=None, gt=0)
    deadline_days: int | None = Field(default=None, gt=0)
    raw_text: str | None = None
    parsed_by: str | None = None


class ApproveIn(BaseModel):
    party: str
    factory_id: str | None = None
    approve: bool = True
    note: str = ""


class CancelIn(BaseModel):
    reason: str = "Supplier cancelled"


class PassportAction(BaseModel):
    note: str = ""
    by: str | None = None


class AskIn(BaseModel):
    query: str = Field(max_length=1000)
    material_tag: str | None = None
    source: str | None = None


class TwinIn(BaseModel):
    supply_factor: float | None = None
    demand_factor: float | None = None
    cancellation_rate: float | None = None
    quality_rejection_rate: float | None = None
    transport_multiplier: float | None = None
    yield_factor: float | None = None
    manual_contact_hours: float | None = None
    approval_hours: float | None = None
    seed: int | None = None


# ------------------------------------------------------------------ system
@router.get("/health")
def health(req: Request):
    try:
        from app.services.knowledge import _kb
        kb_mode = _kb.mode if _kb else "not_loaded"
    except Exception:
        kb_mode = "error"
    d = db(req)
    return {"status": "ok", "database": d.backend, "groq": llm.status(), "vision_model": vision.available(),
            "knowledge_retrieval": kb_mode, "ocr": __import__("app.services.documents", fromlist=["ocr_status"]).ocr_status(),
            "fallbacks_active": [x for x, on in [("deterministic_answers", not llm.status()["configured"]),
                                                 ("manual_category_confirmation", not vision.available()),
                                                 ("local_sqlite", d.backend == "sqlite")] if on]}


@router.post("/session")
def set_session(body: SessionIn):
    if body.role not in ("generator", "manufacturer", "collector", "admin"):
        raise HTTPException(400, "Unknown role")
    r = Response(content='{"ok":true}', media_type="application/json")
    r.set_cookie("role", body.role, max_age=86400 * 30, samesite="lax")
    r.set_cookie("org_id", body.org_id or "", max_age=86400 * 30, samesite="lax")
    return r


@router.get("/meta")
def meta(req: Request):
    d = db(req)
    pick = lambda rows, keys, sort: [{k: r[k] for k in keys} for r in sorted(rows, key=lambda r: tuple(r[k] for k in sort))]
    return {"materials": pick(d.ref("market_prices"), ("material", "category"), ("category", "material")),
            "categories": config.MVP_CATEGORIES,
            "factories": pick(d.ref("factories"), ("factory_id", "name", "city"), ("name",)),
            "manufacturers": pick(d.ref("manufacturers"), ("manufacturer_id", "name", "city", "primary_need"), ("name",)),
            "facilities": pick(d.ref("facilities"), ("facility_id", "name", "facility_type", "city"), ("facility_type",))}


@router.get("/standards")
def standards(req: Request):
    """Buyer-side quality limits per material (used to explain report values on the intake form)."""
    keep = ("material", "category", "max_contamination_pct", "max_moisture_pct", "mandatory_evidence", "reference")
    return {r["material"]: {k: r[k] for k in keep} for r in db(req).ref("quality_standards")}


# ------------------------------------------------------------------ intake
async def _read(upload: UploadFile) -> bytes:
    data = await upload.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large (max 8 MB)")
    return data


@router.post("/intake/classify")
async def classify(req: Request, image: UploadFile = File(...)):
    data = await _read(image)
    ext = (image.filename or "img.jpg").rsplit(".", 1)[-1].lower()[:5]
    if ext not in ("jpg", "jpeg", "png", "webp", "bmp"):
        raise HTTPException(400, "Upload a JPG, PNG or WEBP photo")
    name = f"{new_id('IMG')}.{ext}"
    (config.UPLOAD_DIR / name).write_bytes(data)
    res = vision.classify(data)
    db(req).audit(actor(req), "vision_classify", "image", name, res.get("message", ""), res,
                  ai_involved=res.get("available", False), provenance="AI-estimated" if res.get("available") else "manual")
    return {**res, "image_path": name}


@router.post("/intake/extract")
async def extract(req: Request, report: UploadFile = File(...)):
    data = await _read(report)
    res = documents.extract_properties(data, report.filename or "report.txt")
    db(req).audit(actor(req), "report_extraction", "report", report.filename or "", res.get("message", ""),
                  {"method": res.get("method"), "extracted_by": res.get("extracted_by"), "properties": res.get("properties")},
                  ai_involved=bool(res.get("extracted_by", "") and "groq" in (res.get("extracted_by") or "")),
                  provenance="AI-extracted" if res.get("ok") else "none")
    return res


@router.post("/batches")
def create_batch(req: Request, body: BatchIn):
    data = body.model_dump()
    if data.get("report"):
        data["report"] = {k: v for k, v in data["report"].items()}
    return wf(req).create_batch(data, actor(req))


@router.get("/batches")
def list_batches(req: Request, factory_id: str | None = None, status: str | None = None, material: str | None = None):
    q, p = "SELECT b.*, f.name AS factory_name, f.city, f.lat, f.lon FROM batches b JOIN factories f ON f.factory_id=b.factory_id WHERE 1=1", {}
    if factory_id:
        q += " AND b.factory_id=:f"
        p["f"] = factory_id
    if status:
        q += " AND b.status=:s"
        p["s"] = status
    if material:
        q += " AND b.material=:m"
        p["m"] = material
    return db(req).all(q + " ORDER BY b.created_at DESC, b.batch_id DESC", **p)


@router.get("/supply")
def supply_feed(req: Request, manufacturer_id: str | None = None, limit: int = 12):
    """Fresh available supply, what each lot can become, and which of this buyer's open requests it fits."""
    w = wf(req)
    ctx = w.context()
    rows = db(req).all("SELECT b.batch_id, b.material, b.category, b.available_t, b.verification_status, b.contamination_pct, b.created_at, "
                       "f.name AS factory_name, f.city FROM batches b JOIN factories f ON f.factory_id=b.factory_id "
                       "WHERE b.status='available' AND b.available_t > 0 ORDER BY b.created_at DESC LIMIT :n", n=max(1, min(limit, 40)))
    mine = db(req).all("SELECT demand_id, material, status FROM demands WHERE manufacturer_id=:m AND status IN ('open','matched','no_supply')",
                       m=manufacturer_id) if manufacturer_id else []
    for r in rows:
        r["outputs"] = w.outputs_for(r["material"], ctx)
        r["fits"] = [d["demand_id"] for d in mine if r["material"] in w._sources(ctx, d["material"])]
    return rows


class PickupIn(BaseModel):
    batch_id: str
    collector_id: str


@router.get("/pickups")
def list_pickups(req: Request, active: bool = False):
    return wf(req).pickups(active_only=active)


@router.post("/pickups")
def accept_pickup(req: Request, body: PickupIn):
    return wf(req).accept_pickup(body.batch_id, body.collector_id, actor(req))


@router.post("/pickups/{pickup_id}/{action}")
def advance_pickup(req: Request, pickup_id: str, action: str):
    return wf(req).advance_pickup(pickup_id, action, actor(req))


@router.get("/batches/{batch_id}")
def get_batch(req: Request, batch_id: str):
    from app.services.engine import check_quality
    d = db(req)
    b = d.get("batches", "batch_id", batch_id)
    if not b:
        raise HTTPException(404, "Batch not found")
    b["quality"] = check_quality({**b, "status": "available"}, d.get("quality_standards", "material", b["material"]))
    b["report"] = d.get("quality_reports", "report_id", b["quality_report_id"]) if b["quality_report_id"] else None
    b["offers"] = d.all("SELECT a.*, p.status AS plan_status, p.demand_id FROM allocations a JOIN plans p ON p.plan_id=a.plan_id "
                        "WHERE a.batch_id=:b ORDER BY p.created_at DESC", b=batch_id)
    return b


@router.post("/batches/{batch_id}/cancel")
def cancel_batch(req: Request, batch_id: str, body: CancelIn):
    return wf(req).cancel_batch(batch_id, actor(req), body.reason)


# ------------------------------------------------------------------ demand & matching
@router.post("/demands/parse")
def parse_demand(req: Request, body: DemandText):
    res = nlp.parse_demand(body.text, wf(req).materials())
    if not res["ok"]:
        raise HTTPException(400, res["error"])
    db(req).audit(actor(req), "demand_parsed", "demand", "-", f"Parsed by {res['parsed_by']}", res,
                  ai_involved="groq" in res["parsed_by"], provenance=res["parsed_by"])
    return res


@router.post("/demands")
def create_demand(req: Request, body: DemandIn):
    return wf(req).create_demand(body.model_dump(), actor(req))


@router.get("/demands")
def list_demands(req: Request, manufacturer_id: str | None = None):
    q = "SELECT d.*, m.name AS manufacturer_name FROM demands d JOIN manufacturers m ON m.manufacturer_id=d.manufacturer_id"
    p = {}
    if manufacturer_id:
        q += " WHERE d.manufacturer_id=:m"
        p["m"] = manufacturer_id
    return db(req).all(q + " ORDER BY d.created_at DESC", **p)


@router.post("/demands/{demand_id}/match")
def match(req: Request, demand_id: str):
    return wf(req).match(demand_id, actor(req))


@router.get("/plans")
def list_plans(req: Request, demand_id: str | None = None, factory_id: str | None = None, status: str | None = None):
    q = ("SELECT DISTINCT p.*, d.material, d.quantity_t, m.name AS manufacturer_name FROM plans p "
         "JOIN demands d ON d.demand_id=p.demand_id JOIN manufacturers m ON m.manufacturer_id=d.manufacturer_id")
    p, where = {}, []
    if factory_id:
        q += " JOIN allocations a ON a.plan_id=p.plan_id"
        where.append("a.factory_id=:f")
        p["f"] = factory_id
    if demand_id:
        where.append("p.demand_id=:d")
        p["d"] = demand_id
    if status:
        where.append("p.status IN (" + ",".join(f":s{i}" for i, _ in enumerate(status.split(","))) + ")")
        p.update({f"s{i}": s for i, s in enumerate(status.split(","))})
    if where:
        q += " WHERE " + " AND ".join(where)
    rows = db(req).all(q + " ORDER BY p.created_at DESC, p.rank ASC LIMIT 200", **p)
    for r in rows:
        r["explanation"] = loads(r["explanation"], {})
    return rows


@router.get("/plans/{plan_id}")
def get_plan(req: Request, plan_id: str):
    return wf(req).plan(plan_id)


@router.post("/plans/{plan_id}/approve")
def approve(req: Request, plan_id: str, body: ApproveIn):
    try:
        return wf(req).approve(plan_id, body.party, actor(req), body.factory_id, body.approve, body.note)
    except WorkflowError as e:
        raise HTTPException(e.code, str(e))


@router.get("/graph")
def graph(req: Request):
    return wf(req).context().graph.to_json()


@router.get("/pathways")
def pathways(req: Request, source: str, target: str):
    return wf(req).context().graph.pathways(source, target)


# ------------------------------------------------------------------ passports
@router.get("/passports")
def list_passports(req: Request, plan_id: str | None = None):
    q = ("SELECT pp.*, b.material, b.factory_id, COALESCE(a.output_t, k.quantity_t) AS output_t, COALESCE(a.input_t, k.quantity_t) AS input_t, "
         "k.pickup_id FROM passports pp JOIN batches b ON b.batch_id=pp.batch_id LEFT JOIN allocations a ON a.alloc_id=pp.alloc_id "
         "LEFT JOIN pickups k ON k.pickup_id = 'PK-' || SUBSTR(pp.passport_id, 4)")
    p = {}
    if plan_id:
        q += " WHERE pp.plan_id=:p"
        p["p"] = plan_id
    return db(req).all(q + " ORDER BY pp.created_at DESC LIMIT 200", **p)


@router.get("/passports/{passport_id}")
def get_passport(req: Request, passport_id: str):
    return wf(req).passport(passport_id)


@router.get("/passports/{passport_id}/qr.png")
def passport_qr(req: Request, passport_id: str):
    wf(req).passport(passport_id)
    base = config.BASE_URL if config.BASE_URL and "localhost" not in config.BASE_URL else str(req.base_url).rstrip("/")
    img = qrcode.make(f"{base}/passport/{passport_id}", box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png")


@router.post("/passports/{passport_id}/{action}")
def passport_action(req: Request, passport_id: str, action: str, body: PassportAction):
    return wf(req).passport_event(passport_id, action, body.by or actor(req), body.note)


# ------------------------------------------------------------------ AI copilot, twin, events, admin
@router.post("/rag/ask")
def rag_ask(req: Request, body: AskIn):
    from app.services.knowledge import kb
    t0 = time.perf_counter()
    res = kb().ask(body.query, body.material_tag or None, body.source or None)
    res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    db(req).audit(actor(req), "copilot_query", "knowledge", "-", f"{res['mode']}: {body.query[:80]}",
                  {"mode": res["mode"], "status": res["retrieval"]["status"]}, ai_involved=res["mode"] == "groq_llm",
                  provenance=res["mode"])
    return res


@router.post("/twin/run")
def twin_run(req: Request, body: TwinIn):
    w = wf(req)
    demands = db(req).all("SELECT * FROM demands WHERE is_synthetic = :t", t=True)
    res = twin.simulate(w.context(), demands, body.model_dump())
    db(req).audit(actor(req), "twin_simulation", "twin", "-", "Digital twin scenario run", res["params"])
    return res


@router.get("/events")
async def sse():
    return StreamingResponse(events.stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/events/recent")
def recent_events(after: int = 0):
    return events.recent(after)


@router.get("/audit")
def audit(req: Request, limit: int = 100, entity_id: str | None = None):
    q, p = "SELECT * FROM audit_log", {"l": min(limit, 500)}
    if entity_id:
        q += " WHERE entity_id=:e"
        p["e"] = entity_id
    rows = db(req).all(q + " ORDER BY ts DESC LIMIT :l", **p)
    for r in rows:
        r["details"] = loads(r["details"], {})
    return rows


@router.get("/stats")
def stats(req: Request):
    return wf(req).stats()


@router.get("/transactions")
def transactions(req: Request):
    return db(req).all("SELECT t.*, m.name AS manufacturer_name FROM transactions t LEFT JOIN manufacturers m "
                       "ON m.manufacturer_id=t.manufacturer_id ORDER BY date DESC LIMIT 200")


@router.get("/map")
def map_data(req: Request):
    d = db(req)
    routes = []
    for a in d.all("SELECT a.*, p.status AS plan_status FROM allocations a JOIN plans p ON p.plan_id=a.plan_id "
                   "WHERE p.status IN ('reserved','in_transit','buyer_approved','seller_approved','proposed') "
                   "ORDER BY p.created_at DESC LIMIT 60"):
        routes.append({"plan_id": a["plan_id"], "batch_id": a["batch_id"], "status": a["plan_status"],
                       "stops": loads(a["route"], {}).get("stops", [])})
    return {"factories": d.ref("factories"), "manufacturers": d.ref("manufacturers"),
            "facilities": d.ref("facilities"), "routes": routes,
            "pickups": d.all("SELECT pp.passport_id, pp.status, b.material, a.input_t, f.name, f.lat, f.lon FROM passports pp "
                             "JOIN batches b ON b.batch_id=pp.batch_id JOIN allocations a ON a.alloc_id=pp.alloc_id "
                             "JOIN factories f ON f.factory_id=b.factory_id WHERE pp.status IN ('reserved','in_transit')")}
