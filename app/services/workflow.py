"""DB-backed workflow: intake -> demand -> plans -> human approval -> atomic reservation
-> QR passport -> delivery acceptance, plus autonomous disruption recovery."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from app.db import Database, loads, new_id, now_iso
from app.services import engine, events

_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="dbpar")


def _par(*fns):
    """Run independent DB lookups at the same time: each Supabase round-trip is ~180 ms."""
    return [f.result() for f in [_POOL.submit(fn) for fn in fns]]

CO2_FACTOR = {"Plastic": 1.5, "Metal": 4.0, "Textile": 3.0, "Paper and cardboard": 0.9, "Wood": 0.4}  # t CO2e avoided / t (assumption)
ACTIVE_PLAN = ("proposed", "buyer_approved", "seller_approved", "approved", "reserved", "in_transit")


class WorkflowError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


class Workflow:
    def __init__(self, db: Database):
        self.db = db

    # ---------------------------------------------------------- context
    def context(self) -> engine.Context:
        d = self.db
        return engine.Context(
            d.all("SELECT * FROM batches"), d.ref("factories"), d.ref("facilities"),
            d.ref("manufacturers"), d.ref("quality_standards"),
            d.ref("compatibility"), d.ref("market_prices"),
            d.ref("transformation_rules"))

    def materials(self) -> list[str]:
        return [r["material"] for r in sorted(self.db.ref("market_prices"), key=lambda r: (r["category"], r["material"]))]

    # ---------------------------------------------------------- intake
    def create_batch(self, data: dict, actor="generator") -> dict:
        from agents.guardrails import check_question
        desc = f"{data.get('material', '')} {data.get('description', '')}"
        g = check_question(desc if len(desc.strip()) >= 3 else "waste batch")
        if not g["allowed"]:
            raise WorkflowError(g["reason"])
        if data.get("material") not in self.materials():
            raise WorkflowError("Unknown material. Pick one from the list.")
        if not self.db.ref_by("factories", "factory_id").get(data.get("factory_id")):
            raise WorkflowError("Unknown factory.")
        q = float(data.get("quantity_t") or 0)
        if q <= 0:
            raise WorkflowError("Quantity must be positive.")
        cat = self.db.ref_by("market_prices", "material").get(data["material"])["category"]
        if data.get("ai_category") and data.get("ai_category") != cat and not data.get("category_confirmed"):
            raise WorkflowError(f"AI predicted '{data['ai_category']}' but material is '{cat}'. Confirm the category to continue.")
        if data.get("ai_category") and not data.get("category_confirmed"):
            raise WorkflowError("The category was guessed by AI from the photo. Tick 'I confirm the material category is correct' to publish.")
        bid = new_id("B")
        rid = None
        ver = data.get("verification_status") or "self-reported"
        if data.get("report"):
            rep = data["report"]
            rid = new_id("QR")
            self.db.insert("quality_reports", {
                "report_id": rid, "batch_id": bid, "lab": rep.get("lab"), "contamination_pct": rep.get("contamination_pct"),
                "moisture_pct": rep.get("moisture_pct"), "report_date": rep.get("report_date"),
                "verified": ver == engine.VERIFIED, "raw_text": (rep.get("text_preview") or "")[:2000],
                "extracted_by": rep.get("extracted_by")})
        price = data.get("price_inr_per_t") or self.db.ref_by("market_prices", "material").get(data["material"])["secondary_price_inr_per_t"]
        rec = {"batch_id": bid, "factory_id": data["factory_id"], "material": data["material"], "category": cat,
               "quantity_t": q, "available_t": q, "contamination_pct": data.get("contamination_pct"),
               "moisture_pct": data.get("moisture_pct"), "verification_status": ver, "quality_report_id": rid,
               "price_inr_per_t": float(price), "status": "available", "image_path": data.get("image_path"),
               "ai_category": data.get("ai_category"), "ai_confidence": data.get("ai_confidence"),
               "is_synthetic": False, "created_at": now_iso()}
        self.db.insert("batches", rec)
        std = self.db.ref_by("quality_standards", "material").get(data["material"])
        q_res = engine.check_quality(rec, std)
        self.db.audit(actor, "batch_registered", "batch", bid, f"{q} t {data['material']} registered ({ver}).",
                      {"quality": q_res, "ai_category": data.get("ai_category"), "ai_confidence": data.get("ai_confidence")},
                      ai_involved=bool(data.get("ai_category") or data.get("report")),
                      provenance="AI-estimated + user-confirmed" if data.get("ai_category") else ver)
        events.publish("batch", f"New batch: {q} t {data['material']}", {"batch_id": bid}, roles=["manufacturer", "collector", "admin"])
        # Route the new supply: every open request it can serve is re-matched in the background, so the buyer sees it
        # without doing anything. Fallback: if nobody needs it yet, it stays listed as available supply and is picked
        # up automatically the next time any matching request is created or re-run.
        routing = {"demands": [], "outputs": [], "auto_matching": False}
        try:
            ctx = self.context()
            routing["outputs"] = self.outputs_for(data["material"], ctx)
            ds = self.demands_for_supply(data["material"], ctx) if q_res["status"] not in ("fail", "blocked") else []
            routing["demands"] = [{k: x[k] for k in ("demand_id", "material", "quantity_t", "manufacturer_name")} for x in ds]
            if ds:
                routing["auto_matching"] = True
                threading.Thread(target=self.auto_match_new_supply, args=(bid, data["material"], [x["demand_id"] for x in ds]),
                                 daemon=True).start()
        except Exception as e:  # routing must never block publishing
            routing["error"] = str(e)[:200]
        return {**rec, "quality": q_res, "routing": routing}

    # ---------------------------------------------------------- collector pickups of newly published lots
    PICKUP_FLOW = {"collect": ("assigned", "collected"), "deliver": ("collected", "at_facility")}

    def accept_pickup(self, batch_id: str, collector_id: str, actor="collector") -> dict:
        b = self.db.get("batches", "batch_id", batch_id)
        if not b or b["status"] != "available" or (b["available_t"] or 0) <= 0:
            raise WorkflowError("This lot is no longer available for pickup.")
        col = self.db.ref_by("factories", "factory_id").get(collector_id)
        if not col:
            raise WorkflowError("Pick your collector organisation first.")
        if self.db.one("SELECT pickup_id FROM pickups WHERE batch_id=:b AND status IN ('assigned','collected')", b=batch_id):
            raise WorkflowError("Another collector has already accepted this pickup.")
        ctx = self.context()
        src = ctx.factories[b["factory_id"]]
        here = (src["lat"], src["lon"])
        # destination: the facility for the first processing step on the shortest pathway, nearest to the lot
        ftype, process = None, "Sorting / aggregation"
        for out in self.outputs_for(b["material"], ctx):
            for pw in ctx.graph.pathways(b["material"], out):
                if pw["stages"] and (ftype is None or len(pw["stages"]) < ftype[1]):
                    ftype = (pw["stages"][0]["facility_type"], len(pw["stages"]), pw["stages"][0]["process"])
        fac = ctx.nearest_facility(ftype[0], here) if ftype else None
        if fac is None:
            fac = min(ctx.facilities, key=lambda f: engine.haversine_km(here, (f["lat"], f["lon"])))
        else:
            process = ftype[2]
        leg1, leg2 = engine.road_km((col["lat"], col["lon"]), here), engine.road_km(here, (fac["lat"], fac["lon"]))
        route = {"stops": [{"type": "collector", "name": col["name"], "lat": col["lat"], "lon": col["lon"]},
                           {"type": "origin", "name": src["name"], "lat": src["lat"], "lon": src["lon"]},
                           {"type": "facility", "name": fac["name"], "lat": fac["lat"], "lon": fac["lon"], "process": process}]}
        pid = new_id("PK")
        rec = {"pickup_id": pid, "batch_id": batch_id, "collector_id": collector_id, "facility_id": fac["facility_id"], "process": process,
               "quantity_t": float(b["available_t"]), "distance_km": round(leg1 + leg2, 1), "route": json.dumps(route), "status": "assigned",
               "created_at": now_iso(), "updated_at": now_iso(), "history": json.dumps([{"status": "assigned", "at": now_iso(), "by": col["name"]}])}
        self.db.insert("pickups", rec)
        # every pickup travels with a QR material passport (same id suffix), so it shows in the passport views
        self.db.insert("passports", {"passport_id": "PP-" + pid[3:], "plan_id": None, "alloc_id": None, "batch_id": batch_id, "status": "reserved",
                                     "created_at": now_iso(), "delivered_at": None, "accepted_by": None,
                                     "history": json.dumps([{"ts": now_iso(), "event": "pickup accepted", "by": col["name"],
                                                             "note": f"To {fac['name']} for {process} · {rec['distance_km']} km"}])})
        self.db.audit(actor, "pickup_accepted", "batch", batch_id, f"{col['name']} accepted pickup of {b['available_t']} t {b['material']} → {fac['name']}.",
                      {"pickup_id": pid, "distance_km": rec["distance_km"]}, provenance="shortest road route")
        events.publish("pickup", f"Pickup accepted: {b['available_t']} t {b['material']} by {col['name']}", {"batch_id": batch_id, "pickup_id": pid},
                       roles=["generator", "collector", "admin"])
        return self.pickup(pid)

    def advance_pickup(self, pickup_id: str, action: str, actor="collector") -> dict:
        p = self.db.get("pickups", "pickup_id", pickup_id)
        if not p:
            raise WorkflowError("Pickup not found", 404)
        if action not in self.PICKUP_FLOW or p["status"] != self.PICKUP_FLOW[action][0]:
            raise WorkflowError(f"Cannot '{action}' a pickup that is {p['status']}.")
        new = self.PICKUP_FLOW[action][1]
        hist = loads(p["history"], []) + [{"status": new, "at": now_iso()}]
        self.db.update("pickups", "pickup_id", pickup_id, {"status": new, "updated_at": now_iso(), "history": json.dumps(hist)})
        pp = self.db.get("passports", "passport_id", "PP-" + pickup_id[3:])
        if pp:
            fac = (self.db.get("facilities", "facility_id", p["facility_id"]) or {}).get("name", "processor")
            ev = {"collected": ("in_transit", "collected · on the road"), "at_facility": ("delivered", f"delivered to {fac}")}[new]
            ch = {"status": ev[0], "history": json.dumps(loads(pp["history"], []) + [{"ts": now_iso(), "event": ev[1], "by": actor, "note": ""}])}
            if new == "at_facility":
                ch.update(delivered_at=now_iso(), accepted_by=fac)
            self.db.update("passports", "passport_id", pp["passport_id"], ch)
        self.db.audit(actor, f"pickup_{new}", "batch", p["batch_id"], f"Pickup {pickup_id} {new.replace('_', ' ')}.", {})
        events.publish("pickup", f"Pickup {pickup_id}: {new.replace('_', ' ')}", {"pickup_id": pickup_id}, roles=["generator", "collector", "admin"])
        return self.pickup(pickup_id)

    def pickup(self, pickup_id: str) -> dict:
        return self.pickups(pickup_id=pickup_id)[0]

    def pickups(self, pickup_id: str | None = None, active_only=False) -> list[dict]:
        q = ("SELECT k.*, b.material, f.name AS facility_name, c.name AS collector_name, s.name AS source_name "
             "FROM pickups k JOIN batches b ON b.batch_id=k.batch_id LEFT JOIN facilities f ON f.facility_id=k.facility_id "
             "LEFT JOIN factories c ON c.factory_id=k.collector_id LEFT JOIN factories s ON s.factory_id=b.factory_id WHERE 1=1")
        p = {}
        if pickup_id:
            q += " AND k.pickup_id=:p"
            p["p"] = pickup_id
        if active_only:
            q += " AND k.status IN ('assigned','collected')"
        rows = self.db.all(q + " ORDER BY k.created_at DESC", **p)
        for r in rows:
            r["passport_id"] = "PP-" + r["pickup_id"][3:]
            r["route"] = loads(r["route"], {})
            r["history"] = loads(r["history"], [])
        if pickup_id and not rows:
            raise WorkflowError("Pickup not found", 404)
        return rows

    # ---------------------------------------------------------- supply routing
    _BUSY = "('buyer_approved','seller_approved','approved','reserved','in_transit')"

    def _sources(self, ctx, material):
        return set().union(*[ctx.graph.sources_for(a["acceptable_material"]) for a in ctx.acceptable(material)])

    def outputs_for(self, material: str, ctx=None) -> list[str]:
        """Materials buyers can request that this waste can become (directly, as a substitute, or after processing)."""
        ctx = ctx or self.context()
        return [m for m in self.materials() if m != material and material in self._sources(ctx, m)]

    def demands_for_supply(self, material: str, ctx=None) -> list[dict]:
        """Open requests this material could serve, skipping ones whose plan is already approved or moving."""
        ctx = ctx or self.context()
        rows = self.db.all("SELECT d.*, m.name AS manufacturer_name FROM demands d JOIN manufacturers m ON m.manufacturer_id=d.manufacturer_id "
                           "WHERE d.status IN ('open','matched','no_supply') AND NOT EXISTS (SELECT 1 FROM plans p WHERE p.demand_id=d.demand_id "
                           f"AND p.status IN {self._BUSY}) ORDER BY d.created_at DESC")
        return [d for d in rows if material in self._sources(ctx, d["material"])]

    def auto_match_new_supply(self, batch_id: str, material: str, demand_ids: list[str]):
        for did in demand_ids:
            try:
                r = self.match(did, actor="automation", reason=f"New supply {batch_id} ({material}) published")
                used = any(a["batch_id"] == batch_id for p in r["plans"] for a in p["allocations"])
                man = (r["demand"] or {}).get("manufacturer_id")
                events.publish("match", f"New {material} supply {'is in' if used else 'was checked for'} your request {did}",
                               {"demand_id": did, "batch_id": batch_id, "manufacturer_id": man, "used": used}, roles=["manufacturer", "collector", "admin"])
            except Exception as e:
                self.db.audit("automation", "auto_match_failed", "demand", did, f"Auto-match for {batch_id} failed: {str(e)[:150]}", {})

    # ---------------------------------------------------------- demand
    def create_demand(self, data: dict, actor="manufacturer") -> dict:
        if data.get("material") not in self.materials():
            raise WorkflowError("Unknown material.")
        if not self.db.ref_by("manufacturers", "manufacturer_id").get(data.get("manufacturer_id")):
            raise WorkflowError("Unknown manufacturer.")
        q = float(data.get("quantity_t") or 0)
        if q <= 0:
            raise WorkflowError("Quantity must be positive.")
        did = new_id("D")
        rec = {"demand_id": did, "manufacturer_id": data["manufacturer_id"], "material": data["material"], "quantity_t": q,
               "max_distance_km": data.get("max_distance_km"), "max_price_inr_per_t": data.get("max_price_inr_per_t"),
               "deadline_days": data.get("deadline_days"), "status": "open", "raw_text": data.get("raw_text"),
               "parsed_by": data.get("parsed_by"), "is_synthetic": False, "created_at": now_iso()}
        self.db.insert("demands", rec)
        self.db.audit(actor, "demand_created", "demand", did, f"Demand for {q} t {data['material']}.",
                      {"raw_text": data.get("raw_text"), "parsed_by": data.get("parsed_by")},
                      ai_involved=bool(data.get("parsed_by", "") and "groq" in (data.get("parsed_by") or "")),
                      provenance=data.get("parsed_by") or "form")
        return rec

    # ---------------------------------------------------------- matching
    def match(self, demand_id: str, actor="automation", exclude: set | None = None, parent_plan_id: str | None = None,
              reason: str | None = None) -> dict:
        d = self.db.get("demands", "demand_id", demand_id)
        if not d:
            raise WorkflowError("Demand not found", 404)
        t0 = time.perf_counter()
        ctx = self.context()
        res = engine.generate_plan_options(ctx, d, exclude)
        # retire old proposals for this demand
        self.db.execute("UPDATE plans SET status='superseded' WHERE demand_id=:d AND status IN ('proposed','buyer_approved','seller_approved')",
                        d=demand_id)
        refs = self._references(d)
        plans = []
        for o in res["options"]:
            pid = new_id("PL")
            status = "proposed" if o["viable"] else "rejected"
            expl = {"reasons": o["reasons"], "cost_breakdown": o["cost_breakdown"], "multi_stage": o["multi_stage"],
                    "substitution": o["substitution"], "shortfall_t": o["shortfall_t"], "virgin_price_per_t": o["virgin_price_per_t"],
                    "rejected_candidates": res["rejected"][:15], "candidates_considered": res["candidates"],
                    "solve_ms": o["solve_ms"], "references": refs, "recovery_reason": reason}
            with self.db.engine.begin() as c:
                self.db.insert("plans", {"plan_id": pid, "demand_id": demand_id, "status": status, "strategy": o["strategy"],
                                         "rank": o["rank"], "total_output_t": o["total_output_t"], "total_cost_inr": o["total_cost_inr"],
                                         "cost_per_t": o["cost_per_t"], "fulfillment_pct": o["fulfillment_pct"], "viable": o["viable"],
                                         "explanation": expl, "parent_plan_id": parent_plan_id, "buyer_approved": False,
                                         "created_at": now_iso()}, conn=c)
                for a in o["allocations"]:
                    self.db.insert("allocations", {
                        "alloc_id": new_id("AL"), "plan_id": pid, "batch_id": a["batch_id"], "factory_id": a["factory_id"],
                        "input_t": a["input_t"], "output_t": a["output_t"], "pathway": a["pathway"], "route": a["route"],
                        "material_cost": a["material_cost"], "transport_cost": a["transport_cost"],
                        "processing_cost": a["processing_cost"], "distance_km": a["distance_km"], "seller_approved": False,
                        "quality_status": a["quality"]["status"], "substitution": a["substitution"], "status": "proposed"}, conn=c)
                if not o["viable"]:
                    self.db.audit("automation", "plan_auto_rejected", "plan", pid, "; ".join(o["reasons"]), expl, conn=c)
            plans.append(pid)
        ms = (time.perf_counter() - t0) * 1000
        self.db.update("demands", "demand_id", demand_id, {"status": "matched" if plans else "no_supply"})
        self.db.audit(actor, "matching_run", "demand", demand_id,
                      f"{len(plans)} plan(s) from {res['candidates']} candidates; {len(res['rejected'])} batches rejected.",
                      {"plans": plans, "ms": round(ms, 1)}, ai_involved=bool(refs), provenance="NetworkX + OR-Tools (deterministic)")
        return {"demand": d, "plans": [self.plan(p) for p in plans], "rejected": res["rejected"],
                "candidates": res["candidates"], "elapsed_ms": round(ms, 1)}

    def _references(self, d) -> list[dict]:
        try:
            from app.services.knowledge import ready, warm
            k = ready()
            if k is None:  # still loading: never block matching on the knowledge base
                warm()
                return []
            cat = (self.db.ref_by("market_prices", "material").get(d["material"]) or {}).get("category")
            r = k.search(f"{d['material']} recycling reuse secondary raw material", material_tag=cat, top_k=3)
            return [{k: x[k] for k in ("chunk_id", "source", "score", "preview")} for x in r["results"]] if r["status"] == "match" else []
        except Exception:
            return []

    # ---------------------------------------------------------- plan views
    def plan(self, plan_id: str) -> dict:
        bcols = ("material", "category", "contamination_pct", "moisture_pct", "verification_status", "status")
        p, allocs, passports = _par(
            lambda: self.db.one("SELECT p.*, " + ", ".join(f"d.{k} AS d_{k}" for k in self._demand_cols()) +
                                " FROM plans p LEFT JOIN demands d ON d.demand_id=p.demand_id WHERE p.plan_id=:p", p=plan_id),
            lambda: self.db.all("SELECT a.*, " + ", ".join(f"b.{k} AS b_{k}" for k in bcols) +
                                " FROM allocations a LEFT JOIN batches b ON b.batch_id=a.batch_id WHERE a.plan_id=:p", p=plan_id),
            lambda: self.db.all("SELECT passport_id, batch_id, status FROM passports WHERE plan_id=:p", p=plan_id))
        if not p:
            raise WorkflowError("Plan not found", 404)
        demand = {k: p.pop(f"d_{k}", None) for k in self._demand_cols()}
        p["explanation"] = loads(p["explanation"], {})
        # One joined query instead of two lookups per allocation (each Supabase round-trip is ~180 ms).
        factories = self.db.ref_by("factories", "factory_id")
        for a in allocs:
            a["pathway"] = loads(a["pathway"], {})
            a["route"] = loads(a["route"], {})
            a["batch"] = {k: a.pop(f"b_{k}", None) for k in bcols}
            a["factory_name"] = (factories.get(a["factory_id"]) or {}).get("name")
        p["allocations"] = allocs
        p["demand"] = demand if demand.get("demand_id") else None
        m = self.db.ref_by("manufacturers", "manufacturer_id").get(p["demand"]["manufacturer_id"]) if p["demand"] else None
        p["manufacturer"] = m
        p["passports"] = passports
        return p

    def _demand_cols(self):
        if not hasattr(self, "_dcols"):
            self._dcols = sorted(self.db.columns("demands"))
        return self._dcols

    # ---------------------------------------------------------- approvals
    def approve(self, plan_id: str, party: str, actor: str, factory_id: str | None = None, approve=True, note="") -> dict:
        p = self.db.get("plans", "plan_id", plan_id)
        if not p:
            raise WorkflowError("Plan not found", 404)
        if p["status"] not in ("proposed", "buyer_approved", "seller_approved"):
            raise WorkflowError(f"Plan is '{p['status']}' and cannot be approved.")
        if not approve:
            self.db.update("plans", "plan_id", plan_id, {"status": "declined"})
            self.db.audit(actor, f"{party}_declined", "plan", plan_id, note or "Declined by human.")
            events.publish("plan", f"Plan {plan_id} declined by {party}", {"plan_id": plan_id}, "warning")
            return self.plan(plan_id)
        if party == "buyer":
            self.db.update("plans", "plan_id", plan_id, {"buyer_approved": True})
        elif party == "seller":
            q = "UPDATE allocations SET seller_approved=:t WHERE plan_id=:p" + (" AND factory_id=:f" if factory_id else "")
            self.db.execute(q, t=True, p=plan_id, f=factory_id)
        else:
            raise WorkflowError("party must be buyer or seller")
        self.db.audit(actor, f"{party}_approved", "plan", plan_id, f"{party.title()} approved plan" + (f" for {factory_id}" if factory_id else ""),
                      {"note": note}, provenance="human")
        allocs = self.db.all("SELECT seller_approved, factory_id FROM allocations WHERE plan_id=:p", p=plan_id)
        p = self.db.get("plans", "plan_id", plan_id)
        sellers_ok = all(bool(a["seller_approved"]) for a in allocs)
        if p["buyer_approved"] and sellers_ok:
            return self.reserve(plan_id, actor)
        self.db.update("plans", "plan_id", plan_id, {"status": "buyer_approved" if p["buyer_approved"] else "seller_approved"})
        names = self.db.ref_by("factories", "factory_id")
        waiting = sorted({(names.get(a["factory_id"]) or {}).get("name", a["factory_id"]) for a in allocs if not a["seller_approved"]})
        who = ("buyer" if not p["buyer_approved"] else "") + (" and " if not p["buyer_approved"] and waiting else "") + \
              (f"seller{'s' if len(waiting) > 1 else ''} " + ", ".join(waiting[:3]) + (f" +{len(waiting) - 3} more" if len(waiting) > 3 else "") if waiting else "")
        events.publish("approval", f"Plan {plan_id}: {party} approved. Waiting for {who}", {"plan_id": plan_id, "waiting_sellers": waiting},
                       roles=["generator", "collector", "manufacturer", "admin"])
        return self.plan(plan_id)

    def reserve(self, plan_id: str, actor="automation") -> dict:
        """Atomic: every allocation's tonnes are decremented in one transaction or none are."""
        allocs = self.db.all("SELECT * FROM allocations WHERE plan_id=:p", p=plan_id)
        p = self.db.get("plans", "plan_id", plan_id)
        try:
            with self.db.engine.begin() as c:
                for a in allocs:
                    n = c.execute(text("UPDATE batches SET available_t = available_t - :q "
                                       "WHERE batch_id=:b AND status='available' AND available_t >= :q - 0.0001"),
                                  {"q": a["input_t"], "b": a["batch_id"]}).rowcount
                    if n != 1:
                        raise WorkflowError(f"Batch {a['batch_id']} no longer has {a['input_t']} t available (duplicate allocation prevented).", 409)
                for a in allocs:
                    pid = new_id("PP")
                    hist = [{"ts": now_iso(), "event": "reserved", "by": actor}]
                    self.db.insert("passports", {"passport_id": pid, "plan_id": plan_id, "alloc_id": a["alloc_id"], "batch_id": a["batch_id"],
                                                 "status": "reserved", "created_at": now_iso(), "history": hist}, conn=c)
                    c.execute(text("UPDATE allocations SET status='reserved' WHERE alloc_id=:a"), {"a": a["alloc_id"]})
                c.execute(text("UPDATE plans SET status='reserved' WHERE plan_id=:p"), {"p": plan_id})
                c.execute(text("UPDATE plans SET status='superseded' WHERE demand_id=:d AND plan_id<>:p AND status IN ('proposed','buyer_approved','seller_approved')"),
                          {"d": p["demand_id"], "p": plan_id})
                c.execute(text("UPDATE demands SET status='reserved' WHERE demand_id=:d"), {"d": p["demand_id"]})
                self.db.audit(actor, "inventory_reserved", "plan", plan_id, f"Reserved {len(allocs)} allocation(s); QR passports issued.", conn=c)
        except WorkflowError as e:
            self.db.update("plans", "plan_id", plan_id, {"status": "reservation_failed"})
            self.db.audit("automation", "reservation_failed", "plan", plan_id, str(e))
            events.publish("disruption", f"Reservation failed for {plan_id}: re-planning", {"plan_id": plan_id}, "warning")
            self.match(p["demand_id"], parent_plan_id=plan_id, reason=str(e))
            raise
        events.publish("reserved", f"Plan {plan_id} reserved, passports issued", {"plan_id": plan_id}, "success")
        return self.plan(plan_id)

    # ---------------------------------------------------------- disruption recovery
    def cancel_batch(self, batch_id: str, actor: str, reason="Supplier cancelled") -> dict:
        t0 = time.perf_counter()
        b = self.db.get("batches", "batch_id", batch_id)
        if not b:
            raise WorkflowError("Batch not found", 404)
        affected = self.db.all(
            "SELECT DISTINCT p.plan_id, p.demand_id, p.status FROM plans p JOIN allocations a ON a.plan_id=p.plan_id "
            "WHERE a.batch_id=:b AND p.status IN ('proposed','buyer_approved','seller_approved','approved','reserved')", b=batch_id)
        with self.db.engine.begin() as c:
            c.execute(text("UPDATE batches SET status='cancelled', available_t=0 WHERE batch_id=:b"), {"b": batch_id})
            for p in affected:
                if p["status"] == "reserved":  # release the *other* batches' reserved tonnes
                    for a in self.db.all("SELECT * FROM allocations WHERE plan_id=:p", p=p["plan_id"]):
                        if a["batch_id"] != batch_id:
                            c.execute(text("UPDATE batches SET available_t = available_t + :q WHERE batch_id=:b AND status='available'"),
                                      {"q": a["input_t"], "b": a["batch_id"]})
                    c.execute(text("UPDATE passports SET status='void' WHERE plan_id=:p"), {"p": p["plan_id"]})
                c.execute(text("UPDATE plans SET status='disrupted' WHERE plan_id=:p"), {"p": p["plan_id"]})
                c.execute(text("UPDATE allocations SET status='cancelled' WHERE plan_id=:p"), {"p": p["plan_id"]})
            self.db.audit(actor, "batch_cancelled", "batch", batch_id, f"{reason}. {len(affected)} plan(s) disrupted.",
                          {"affected": affected}, provenance="human", conn=c)
        recovery = []
        for p in {x["demand_id"]: x for x in affected}.values():
            r = self.match(p["demand_id"], actor="recovery_agent", exclude={batch_id}, parent_plan_id=p["plan_id"],
                           reason=f"Replacement after {reason.lower()} of batch {batch_id}")
            best = r["plans"][0] if r["plans"] else None
            recovery.append({"demand_id": p["demand_id"], "old_plan_id": p["plan_id"],
                             "new_plan_id": best["plan_id"] if best else None,
                             "fulfillment_pct": best["fulfillment_pct"] if best else 0})
            self.db.audit("recovery_agent", "replacement_proposed", "demand", p["demand_id"],
                          f"Replacement plan {best['plan_id'] if best else 'none'} needs renewed approval.",
                          {"old_plan": p["plan_id"]}, ai_involved=False, provenance="NetworkX + OR-Tools")
        ms = (time.perf_counter() - t0) * 1000
        events.publish("disruption", f"Batch {batch_id} cancelled: {len(recovery)} replacement plan(s) ready for approval",
                       {"batch_id": batch_id, "recovery": recovery, "recovery_ms": round(ms, 1)}, "warning")
        return {"batch_id": batch_id, "affected_plans": affected, "recovery": recovery, "recovery_ms": round(ms, 1)}

    # ---------------------------------------------------------- passports
    def passport(self, passport_id: str) -> dict:
        pp = self.db.get("passports", "passport_id", passport_id)
        if not pp:
            raise WorkflowError("Passport not found", 404)
        pp["history"] = loads(pp["history"], [])
        if not pp.get("plan_id") and str(pp["passport_id"]).startswith("PP-"):
            ks = self.pickups(pickup_id="PK-" + pp["passport_id"][3:]) if self.db.get("pickups", "pickup_id", "PK-" + pp["passport_id"][3:]) else []
            if ks:
                k = ks[0]
                b = self.db.get("batches", "batch_id", pp["batch_id"]) or {}
                fac = self.db.get("facilities", "facility_id", k["facility_id"]) or {}
                rep = self.db.get("quality_reports", "report_id", b.get("quality_report_id")) if b.get("quality_report_id") else None
                return {**pp, "pickup": k, "batch": b, "origin": self.db.ref_by("factories", "factory_id").get(b.get("factory_id")) or {},
                        "quality_report": rep, "destination": {"name": fac.get("name"), "city": fac.get("city")},
                        "demand": {"material": f"for {k['process']} at the processor"},
                        "allocation": {"input_t": k["quantity_t"], "output_t": k["quantity_t"], "pathway": {"stages": []}, "route": k["route"]}}
        a, b, d = _par(lambda: self.db.get("allocations", "alloc_id", pp["alloc_id"]) or {},
                       lambda: self.db.get("batches", "batch_id", pp["batch_id"]) or {},
                       lambda: self.db.one("SELECT d.* FROM demands d JOIN plans p ON p.demand_id=d.demand_id WHERE p.plan_id=:p",
                                           p=pp["plan_id"]) or {})
        f = self.db.ref_by("factories", "factory_id").get(b.get("factory_id")) or {}
        rep = self.db.get("quality_reports", "report_id", b.get("quality_report_id")) if b.get("quality_report_id") else None
        m = self.db.ref_by("manufacturers", "manufacturer_id").get(d.get("manufacturer_id")) or {}
        return {**pp, "batch": b, "origin": f, "quality_report": rep, "destination": m, "demand": d,
                "allocation": {**a, "pathway": loads(a.get("pathway"), {}), "route": loads(a.get("route"), {})}}

    def passport_event(self, passport_id: str, action: str, actor: str, note="") -> dict:
        pp = self.db.get("passports", "passport_id", passport_id)
        if not pp:
            raise WorkflowError("Passport not found", 404)
        flow = {"dispatch": ("reserved", "in_transit"), "accept": ("in_transit", "delivered"), "reject": ("in_transit", "rejected")}
        if action not in flow:
            raise WorkflowError("Unknown action")
        if not pp.get("plan_id") and self.db.get("pickups", "pickup_id", "PK-" + passport_id[3:]):
            if action == "reject":
                raise WorkflowError("A processor pickup cannot be rejected here; cancel the lot instead.")
            k = self.db.get("pickups", "pickup_id", "PK-" + passport_id[3:])
            if action == "accept" and k["status"] == "assigned":
                self.advance_pickup(k["pickup_id"], "collect", actor)
            self.advance_pickup(k["pickup_id"], "collect" if action == "dispatch" else "deliver", actor)
            return self.passport(passport_id)
        frm, to = flow[action]
        if action in ("accept", "reject") and pp["status"] == "reserved":
            frm = "reserved"  # allow direct acceptance on site
        if pp["status"] != frm:
            raise WorkflowError(f"Passport is '{pp['status']}', cannot {action}.")
        hist = loads(pp["history"], []) + [{"ts": now_iso(), "event": to, "by": actor, "note": note}]
        ch = {"status": to, "history": hist}
        if action == "accept":
            ch.update(delivered_at=now_iso(), accepted_by=actor)
        self.db.update("passports", "passport_id", passport_id, ch)
        self.db.audit(actor, f"passport_{action}", "passport", passport_id, note or f"Passport {to}.", provenance="human")
        plan_id = pp["plan_id"]
        if action == "accept":
            a = self.db.get("allocations", "alloc_id", pp["alloc_id"])
            p = self.db.get("plans", "plan_id", plan_id)
            d = self.db.get("demands", "demand_id", p["demand_id"])
            b = self.db.get("batches", "batch_id", pp["batch_id"])
            self.db.insert("transactions", {"transaction_id": new_id("T"), "batch_id": pp["batch_id"], "manufacturer_id": d["manufacturer_id"],
                                            "material": d["material"], "quantity_t": a["output_t"],
                                            "value_inr": round(a["material_cost"] + a["processing_cost"] + a["transport_cost"]),
                                            "co2_avoided_t": round(a["input_t"] * CO2_FACTOR.get(b["category"], 1.0), 2),
                                            "status": "delivered", "date": now_iso()[:10], "plan_id": plan_id, "is_synthetic": False})
            left = self.db.one("SELECT COUNT(*) AS n FROM passports WHERE plan_id=:p AND status<>'delivered'", p=plan_id)["n"]
            if left == 0:
                self.db.update("plans", "plan_id", plan_id, {"status": "delivered"})
                self.db.update("demands", "demand_id", p["demand_id"], {"status": "fulfilled"})
            events.publish("delivery", f"Delivery accepted for passport {passport_id}", {"passport_id": passport_id}, "success")
        elif action == "reject":
            p = self.db.get("plans", "plan_id", plan_id)
            self.db.update("batches", "batch_id", pp["batch_id"], {"status": "quality_rejected"})
            self.db.update("plans", "plan_id", plan_id, {"status": "disrupted"})
            events.publish("disruption", f"Delivery rejected on site for {passport_id}: re-planning", {"passport_id": passport_id}, "warning")
            self.match(p["demand_id"], actor="recovery_agent", exclude={pp["batch_id"]}, parent_plan_id=plan_id,
                       reason=f"Quality rejection at delivery of batch {pp['batch_id']}")
        elif action == "dispatch":
            self.db.update("plans", "plan_id", plan_id, {"status": "in_transit"})
        return self.passport(passport_id)

    # ---------------------------------------------------------- stats
    def stats(self) -> dict:
        d = self.db
        # All the single-number counts in one round-trip (Supabase latency dominates otherwise).
        c = d.one(
            "SELECT (SELECT COUNT(*) FROM transactions) AS tx_n, (SELECT COALESCE(SUM(quantity_t),0) FROM transactions) AS tx_t, "
            "(SELECT COALESCE(SUM(value_inr),0) FROM transactions) AS tx_v, (SELECT COALESCE(SUM(co2_avoided_t),0) FROM transactions) AS tx_co2, "
            "(SELECT COUNT(*) FROM batches WHERE status='available') AS inv_n, "
            "(SELECT COALESCE(SUM(available_t),0) FROM batches WHERE status='available') AS inv_t, "
            "(SELECT COUNT(*) FROM demands WHERE status IN ('open','matched','no_supply')) AS dem_n, "
            "(SELECT COUNT(*) FROM audit_log WHERE action IN ('plan_auto_rejected','reservation_failed')) AS blk_n, "
            "(SELECT COUNT(*) FROM audit_log WHERE ai_involved = :t) AS ai_n", t=True)
        by_status = d.all("SELECT status, COUNT(*) AS n FROM plans GROUP BY status")
        by_cat = d.all("SELECT category, ROUND(CAST(SUM(available_t) AS NUMERIC), 1) AS t FROM batches WHERE status='available' GROUP BY category")
        return {"transactions": {"n": c["tx_n"], "t": c["tx_t"], "v": c["tx_v"], "co2": c["tx_co2"]},
                "inventory": {"n": c["inv_n"], "t": c["inv_t"]}, "plans_by_status": by_status, "inventory_by_category": by_cat,
                "open_demands": c["dem_n"], "blocked_or_rejected": c["blk_n"], "ai_actions": c["ai_n"]}
