"""Deterministic matching + optimization engine (pure functions, no DB, no LLM).

Used both by the live workflow and by the Digital Twin, so the simulator exercises
exactly the same logic the app uses. LLMs never touch any number computed here.
"""
import math
import time

from ortools.linear_solver import pywraplp

from app import config
from app.services.graph import MaterialGraph


# ------------------------------------------------------------------ geo
def haversine_km(a: tuple, b: tuple) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def road_km(a, b) -> float:
    return haversine_km(a, b) * config.ROAD_FACTOR


# -------------------------------------------------------------- quality
VERIFIED = "independently verified"


def check_quality(batch: dict, standard: dict | None, target_standard: dict | None = None) -> dict:
    """pass | conditional | fail | blocked, with human-readable reasons."""
    reasons, status = [], "pass"
    if batch.get("status", "available") != "available":
        return {"status": "fail", "reasons": [f"Batch status is '{batch.get('status')}'."]}
    if standard:
        c, m = batch.get("contamination_pct"), batch.get("moisture_pct")
        if c is not None and c > standard["max_contamination_pct"]:
            status = "fail"
            reasons.append(f"Contamination {c}% is above the {standard['max_contamination_pct']}% limit.")
        if m is not None and m > standard["max_moisture_pct"]:
            status = "fail"
            reasons.append(f"Moisture {m}% is above the {standard['max_moisture_pct']}% limit.")
        if c is None:
            status = "blocked" if status == "pass" else status
            reasons.append("No contamination value on record.")
    mandatory = bool(standard and standard.get("mandatory_evidence")) or bool(target_standard and target_standard.get("mandatory_evidence"))
    ver = batch.get("verification_status")
    if status == "pass":
        if mandatory and ver != VERIFIED:
            status = "blocked"
            reasons.append(f"Needs independent lab verification (currently {ver}).")
        elif ver != VERIFIED:
            status = "conditional"
            reasons.append(f"Quality is {ver}; inspect on delivery.")
    if status == "pass":
        reasons.append("Meets the quality standard (lab-verified).")
    return {"status": status, "reasons": reasons}


# ---------------------------------------------------------- context
class Context:
    """Everything the engine needs, as plain dicts."""

    def __init__(self, batches, factories, facilities, manufacturers, standards, compat, prices, rules):
        self.batches = batches
        self.factories = {f["factory_id"]: f for f in factories}
        self.facilities = facilities
        self.manufacturers = {m["manufacturer_id"]: m for m in manufacturers}
        self.standards = {s["material"]: s for s in standards}
        self.compat = compat
        self.prices = {p["material"]: p for p in prices}
        self.graph = MaterialGraph(rules)

    def acceptable(self, material: str, allow_substitutes=True) -> list[dict]:
        rows = [c for c in self.compat if c["required_material"] == material]
        if not any(c["acceptable_material"] == material for c in rows):
            rows.append({"required_material": material, "acceptable_material": material, "relation": "direct",
                         "requires_approval": False, "notes": "Exact match"})
        if not allow_substitutes:
            rows = [c for c in rows if c["relation"] == "direct"]
        return rows

    def nearest_facility(self, facility_type: str, point) -> dict | None:
        cands = [f for f in self.facilities if f["facility_type"] == facility_type]
        if not cands:
            return None
        return min(cands, key=lambda f: haversine_km(point, (f["lat"], f["lon"])))


def route_for(ctx: Context, origin: tuple, pathway: dict, dest: tuple, transport_mult=1.0):
    """Legs origin -> stage facilities -> manufacturer. Mass shrinks with each stage yield."""
    legs, point, mass, transport, total_km = [], origin, 1.0, 0.0, 0.0
    stops = [{"type": "origin", "lat": origin[0], "lon": origin[1]}]
    for st in pathway["stages"]:
        fac = ctx.nearest_facility(st["facility_type"], point)
        if fac is None:
            return None
        fp = (fac["lat"], fac["lon"])
        km = road_km(point, fp)
        transport += km * config.TRANSPORT_INR_PER_T_KM * transport_mult * mass
        total_km += km
        legs.append({"from": point, "to": fp, "km": round(km, 1)})
        stops.append({"type": "facility", "facility_id": fac["facility_id"], "name": fac["name"],
                      "process": st["process"], "lat": fac["lat"], "lon": fac["lon"]})
        point = fp
        mass *= st["yield_pct"] / 100.0
    km = road_km(point, dest)
    transport += km * config.TRANSPORT_INR_PER_T_KM * transport_mult * mass
    total_km += km
    stops.append({"type": "destination", "lat": dest[0], "lon": dest[1]})
    return {"stops": stops, "distance_km": round(total_km, 1), "transport_cost_per_input_t": transport}


def build_candidates(ctx: Context, demand: dict, exclude: set | None = None, allow_substitutes=True,
                     transport_mult=1.0, yield_factor=1.0, quality_gate=True):
    exclude = exclude or set()
    man = ctx.manufacturers[demand["manufacturer_id"]]
    dest = (man["lat"], man["lon"])
    target_std = ctx.standards.get(demand["material"])
    cands, rejected = [], []
    for acc in ctx.acceptable(demand["material"], allow_substitutes):
        target = acc["acceptable_material"]
        sources = ctx.graph.sources_for(target)
        for b in ctx.batches:
            if b["batch_id"] in exclude or b["material"] not in sources or (b.get("available_t") or 0) <= 1e-6:
                continue
            if b.get("status", "available") != "available":
                continue
            fac = ctx.factories.get(b["factory_id"])
            if not fac:
                continue
            origin = (fac["lat"], fac["lon"])
            # No distance cap: any supplier can serve any buyer. Each leg goes to the nearest suitable facility
            # (shortest road route), and the optimiser already prefers closer lots because transport is costed per t-km.
            q = check_quality(b, ctx.standards.get(b["material"]), target_std)
            if quality_gate and q["status"] in ("fail", "blocked"):
                rejected.append({"batch_id": b["batch_id"], "material": b["material"], "reason": " ".join(q["reasons"]),
                                 "quality_status": q["status"]})
                continue
            best = None
            for pw in ctx.graph.pathways(b["material"], target):
                r = route_for(ctx, origin, pw, dest, transport_mult)
                if r is None:
                    continue
                y = pw["yield"] * yield_factor
                cost_in = float(b["price_inr_per_t"]) + pw["processing_cost_per_input_t"] + r["transport_cost_per_input_t"]
                eff = cost_in / y
                if best is None or eff < best["effective_cost_per_output_t"]:
                    best = {
                        "batch_id": b["batch_id"], "factory_id": b["factory_id"], "material": b["material"],
                        "target_material": target, "relation": acc["relation"],
                        "substitution": acc["relation"] != "direct", "requires_approval": bool(acc["requires_approval"]),
                        "pathway": pw, "route": r, "yield": y, "cap_in_t": float(b["available_t"]),
                        "price_per_t": float(b["price_inr_per_t"]),
                        "processing_cost_per_input_t": pw["processing_cost_per_input_t"],
                        "transport_cost_per_input_t": r["transport_cost_per_input_t"],
                        "cost_per_input_t": cost_in, "effective_cost_per_output_t": eff,
                        "quality": q, "verification_status": b.get("verification_status"),
                    }
            if best:
                cands.append(best)
    return cands, rejected


def optimize(cands: list[dict], qty: float, single_supplier=False, max_suppliers: int | None = None) -> dict:
    """MILP (OR-Tools SCIP): minimise cost + fixed pickup cost, penalise unmet demand."""
    t0 = time.perf_counter()
    if not cands or qty <= 0:
        return {"allocations": [], "output_t": 0.0, "shortfall_t": qty, "solve_ms": 0.0, "status": "no_candidates"}
    solver = pywraplp.Solver.CreateSolver("SCIP") or pywraplp.Solver.CreateSolver("CBC")
    n = len(cands)
    x = [solver.NumVar(0, c["cap_in_t"], f"x{i}") for i, c in enumerate(cands)]
    y = [solver.BoolVar(f"y{i}") for i in range(n)]
    short = solver.NumVar(0, qty, "short")
    for i, c in enumerate(cands):
        solver.Add(x[i] <= c["cap_in_t"] * y[i])
    by_batch = {}
    for i, c in enumerate(cands):
        by_batch.setdefault(c["batch_id"], []).append(i)
    for b, idx in by_batch.items():  # shared batch capacity
        solver.Add(sum(x[i] for i in idx) <= cands[idx[0]]["cap_in_t"])
    solver.Add(sum(c["yield"] * x[i] for i, c in enumerate(cands)) + short >= qty)
    solver.Add(sum(c["yield"] * x[i] for i, c in enumerate(cands)) <= qty)
    if single_supplier:
        solver.Add(sum(y) <= 1)
    elif max_suppliers:
        solver.Add(sum(y) <= max_suppliers)
    penalty = 10 * max(c["effective_cost_per_output_t"] for c in cands) + 1e6
    solver.Minimize(sum(c["cost_per_input_t"] * x[i] + config.FIXED_PICKUP_INR * y[i] for i, c in enumerate(cands))
                    + penalty * short)
    status = solver.Solve()
    ms = (time.perf_counter() - t0) * 1000
    if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        return {"allocations": [], "output_t": 0.0, "shortfall_t": qty, "solve_ms": ms, "status": "infeasible"}
    allocs = []
    for i, c in enumerate(cands):
        v = x[i].solution_value()
        if v > 1e-6:
            allocs.append(alloc_from(c, v))
    out = sum(a["output_t"] for a in allocs)
    return {"allocations": allocs, "output_t": round(out, 3), "shortfall_t": round(max(qty - out, 0), 3),
            "solve_ms": round(ms, 2), "status": "optimal" if status == pywraplp.Solver.OPTIMAL else "feasible"}


def alloc_from(c: dict, input_t: float) -> dict:
    return {
        "batch_id": c["batch_id"], "factory_id": c["factory_id"], "material": c["material"],
        "target_material": c["target_material"], "input_t": round(input_t, 3),
        "output_t": round(input_t * c["yield"], 3), "pathway": c["pathway"], "route": c["route"],
        "material_cost": round(input_t * c["price_per_t"], 2),
        "processing_cost": round(input_t * c["processing_cost_per_input_t"], 2),
        "transport_cost": round(input_t * c["transport_cost_per_input_t"] + config.FIXED_PICKUP_INR, 2),
        "distance_km": c["route"]["distance_km"], "quality": c["quality"], "substitution": c["substitution"],
        "requires_approval": c["requires_approval"], "verification_status": c["verification_status"],
    }


def summarize(demand: dict, result: dict, prices: dict, strategy: str) -> dict:
    allocs = result["allocations"]
    out = sum(a["output_t"] for a in allocs)
    mat = sum(a["material_cost"] for a in allocs)
    proc = sum(a["processing_cost"] for a in allocs)
    trans = sum(a["transport_cost"] for a in allocs)
    total = mat + proc + trans
    qty = float(demand["quantity_t"])
    cpt = total / out if out > 0 else None
    virgin = (prices.get(demand["material"]) or {}).get("virgin_price_inr_per_t")
    max_price = demand.get("max_price_inr_per_t")
    reasons, viable = [], True
    if out <= 1e-6:
        viable = False
        reasons.append("No compatible, quality-approved supply could be found.")
    if cpt is not None and max_price and cpt > float(max_price):
        viable = False
        reasons.append(f"Delivered cost ₹{cpt:,.0f}/t exceeds buyer's ceiling ₹{float(max_price):,.0f}/t.")
    if cpt is not None and virgin and cpt > float(virgin):
        viable = False
        reasons.append(f"Delivered cost ₹{cpt:,.0f}/t is above virgin material price ₹{float(virgin):,.0f}/t.")
    if viable and cpt is not None:
        if virgin:
            reasons.append(f"Saves ₹{float(virgin) - cpt:,.0f}/t ({(1 - cpt / float(virgin)) * 100:.0f}%) vs virgin material.")
        reasons.append(f"Covers {min(out / qty, 1) * 100:.0f}% of the request from {len(allocs)} supplier{'s' if len(allocs) != 1 else ''}.")
        if qty - out > 1e-3:
            reasons.append(f"{qty - out:.1f} t short: not enough quality-approved supply yet. Accepting a substitute can close the gap.")
    multi_stage = any(len(a["pathway"]["stages"]) >= 2 for a in allocs)
    subs = any(a["substitution"] for a in allocs)
    if multi_stage:
        reasons.append("Uses a multi-step recovery pathway.")
    if subs:
        reasons.append("Material substitution: the buyer must approve it.")
    return {
        "strategy": strategy, "allocations": allocs, "total_output_t": round(out, 3),
        "fulfillment_pct": round(min(out / qty, 1.0) * 100, 1) if qty else 0.0,
        "shortfall_t": round(max(qty - out, 0), 3),
        "cost_breakdown": {"material": round(mat, 2), "processing": round(proc, 2), "transport": round(trans, 2)},
        "total_cost_inr": round(total, 2), "cost_per_t": round(cpt, 2) if cpt else None,
        "virgin_price_per_t": virgin, "viable": viable, "reasons": reasons, "multi_stage": multi_stage,
        "substitution": subs, "solve_ms": result.get("solve_ms", 0.0),
    }


def generate_plan_options(ctx: Context, demand: dict, exclude: set | None = None) -> dict:
    """Ranked plan options for a demand (deterministic)."""
    qty = float(demand["quantity_t"])
    cands, rejected = build_candidates(ctx, demand, exclude)
    options = []
    variants = [("optimal_consolidated", dict(), True), ("single_supplier", dict(single_supplier=True), True),
                ("no_substitution", dict(), False)]
    seen = set()
    for name, kw, subs in variants:
        cs = cands if subs else [c for c in cands if not c["substitution"]]
        res = optimize(cs, qty, **kw)
        s = summarize(demand, res, ctx.prices, name)
        key = tuple(sorted((a["batch_id"], round(a["input_t"], 2)) for a in s["allocations"]))
        if key in seen or not s["allocations"]:
            continue
        seen.add(key)
        options.append(s)
    options.sort(key=lambda o: (not o["viable"], -o["fulfillment_pct"], o["cost_per_t"] or 1e12))
    for i, o in enumerate(options):
        o["rank"] = i + 1
    return {"options": options, "candidates": len(cands), "rejected": rejected}
