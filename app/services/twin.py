"""Industrial Digital Twin: runs the SAME scenario through
  (A) conventional nearest-compatible-supplier matching, and
  (B) the EcoLoop engine (quality gate + NetworkX pathways + OR-Tools + auto recovery).
Every metric is computed from the simulation run; nothing is hardcoded."""
import copy
import random
import time

from app.services import engine

DEFAULTS = {"supply_factor": 1.0, "demand_factor": 1.0, "cancellation_rate": 0.15, "quality_rejection_rate": 0.15,
            "transport_multiplier": 1.0, "yield_factor": 1.0, "manual_contact_hours": 6.0, "approval_hours": 2.0, "seed": 7}


def _scenario(base: engine.Context, demands: list[dict], p: dict, rng: random.Random):
    batches = []
    for b in base.batches:
        if b.get("status", "available") != "available" and not b.get("is_synthetic"):
            continue
        nb = copy.deepcopy(b)
        nb["status"] = "available"
        nb["available_t"] = round(float(nb["quantity_t"]) * p["supply_factor"], 3)
        # hidden truth: some batches are actually off-spec
        std = base.standards.get(nb["material"])
        nb["_truly_bad"] = (nb.get("contamination_pct") or 0) > (std["max_contamination_pct"] if std else 99)
        if rng.random() < p["quality_rejection_rate"] and std:
            nb["_truly_bad"] = True
            if nb.get("verification_status") == engine.VERIFIED:  # a lab report would reveal it
                nb["contamination_pct"] = round(std["max_contamination_pct"] * rng.uniform(1.3, 2.5), 2)
        nb["_cancels"] = rng.random() < p["cancellation_rate"]
        batches.append(nb)
    ds = []
    for d in demands:
        nd = copy.deepcopy(d)
        nd["quantity_t"] = round(float(d["quantity_t"]) * p["demand_factor"], 3)
        ds.append(nd)
    ctx = engine.Context(batches, list(base.factories.values()), base.facilities, list(base.manufacturers.values()),
                         list(base.standards.values()), base.compat, list(base.prices.values()), [])
    ctx.graph = base.graph
    return ctx, ds


def _place(x):
    return {"name": x["name"], "city": x.get("city", ""), "lat": x["lat"], "lon": x["lon"]}


def _log(ctx, m, kind, d, b, t, text=None):
    """Record one shipment for the map replay and, for problems, a plain-English event naming the real places."""
    f, man = ctx.factories.get(b["factory_id"]), ctx.manufacturers.get(d["manufacturer_id"])
    if f and man:
        m["shipments"].append({"kind": kind, "t": round(t, 2), "material": b["material"], "for": d["material"],
                               "from": _place(f), "to": _place(man)})
    if text:
        sup = f"{f['name']} ({f['city']})" if f else b["batch_id"]
        buyer = man["name"] if man else "the buyer"
        m["events"].append({"kind": kind, "text": text.format(sup=sup, buyer=buyer, mat=b["material"], need=d["material"], t=t)})


def _cost(c, input_t):
    return input_t * c["cost_per_input_t"] + engine.config.FIXED_PICKUP_INR


def run_baseline(ctx, demands, p):
    """Nearest compatible supplier first, conventional route, no quality gate, manual re-sourcing."""
    stock = {b["batch_id"]: b["available_t"] for b in ctx.batches}
    bad = {b["batch_id"] for b in ctx.batches if b["_truly_bad"]}
    cancels = {b["batch_id"] for b in ctx.batches if b["_cancels"]}
    m = dict(demand_t=0, fulfilled_t=0, cost=0, invalid_tx=0, invalid_t=0, disruptions=0, recovery_hours=[], events=[], shipments=[])
    per = []

    def non_compliant(c, d):  # mandatory certificate missing -> refused at the buyer's incoming QC
        q = engine.check_quality({**byid[c["batch_id"]], "contamination_pct": 0, "moisture_pct": 0},
                                 ctx.standards.get(c["material"]), ctx.standards.get(d["material"]))
        return q["status"] == "blocked"
    byid = {b["batch_id"]: b for b in ctx.batches}
    for d in demands:
        m["demand_t"] += d["quantity_t"]
        cands, _ = engine.build_candidates(ctx, d, allow_substitutes=False, transport_mult=p["transport_multiplier"],
                                           yield_factor=p["yield_factor"], quality_gate=False)
        cands.sort(key=lambda c: c["route"]["distance_km"])
        need, got, cost = d["quantity_t"], 0.0, 0.0
        queue = list(cands)
        contacts_after_cancel = None
        while queue and got < need - 1e-6:
            c = queue.pop(0)
            avail = stock[c["batch_id"]]
            if avail <= 1e-6:
                continue
            take_in = min(avail, (need - got) / c["yield"])
            stock[c["batch_id"]] -= take_in
            if c["batch_id"] in cancels:  # supplier cancels after PO: discovered late, manual re-sourcing
                m["disruptions"] += 1
                _log(ctx, m, "cancel", d, byid[c["batch_id"]], take_in * c["yield"],
                     "{need}: {sup} cancelled its {mat} after the order. Staff start phoning other suppliers.")
                contacts_after_cancel = 0
                continue
            cost += _cost(c, take_in)
            if c["batch_id"] in bad or non_compliant(c, d):  # rejected at the gate after paying transport
                _log(ctx, m, "reject", d, byid[c["batch_id"]], take_in * c["yield"],
                     "{need}: {t:.1f} t of {mat} from {sup} was trucked to {buyer}, then rejected at the gate. Transport already paid.")
                m["invalid_tx"] += 1
                m["invalid_t"] += take_in * c["yield"]
                continue
            got += take_in * c["yield"]
            _log(ctx, m, "ok", d, byid[c["batch_id"]], take_in * c["yield"])
            if contacts_after_cancel is not None:
                contacts_after_cancel += 1
        if contacts_after_cancel is not None:
            m["recovery_hours"].append(max(contacts_after_cancel, 1) * p["manual_contact_hours"])
        m["fulfilled_t"] += got
        m["cost"] += cost
        per.append({"demand_id": d["demand_id"], "material": d["material"], "demand_t": d["quantity_t"], "fulfilled_t": round(got, 2)})
    return m, per


def run_ecoloop(ctx, demands, p):
    bad = {b["batch_id"] for b in ctx.batches if b["_truly_bad"]}
    cancels = {b["batch_id"] for b in ctx.batches if b["_cancels"]}
    m = dict(demand_t=0, fulfilled_t=0, cost=0, invalid_tx=0, invalid_t=0, disruptions=0, recovery_hours=[], prevented=0, events=[], shipments=[])
    prevented = set()
    per = []
    byid = {b["batch_id"]: b for b in ctx.batches}
    def supply_ratio(d):  # usable supply this demand could draw on, relative to what it needs
        cands, _ = engine.build_candidates(ctx, d, transport_mult=p["transport_multiplier"], yield_factor=p["yield_factor"])
        return sum(c["cap_in_t"] * c["yield"] for c in cands) / max(d["quantity_t"], 1e-6)
    # Most-constrained-first: plan the demands with the scarcest compatible supply first (then by deadline),
    # so a flexible order cannot take the only batch a strict order (e.g. food-grade) is able to use.
    for d in sorted(demands, key=lambda d: (supply_ratio(d), d.get("deadline_days") or 99)):
        m["demand_t"] += d["quantity_t"]
        need, got, cost, exclude = d["quantity_t"], 0.0, 0.0, set()
        for attempt in range(4):
            cands, rejected = engine.build_candidates(ctx, {**d, "quantity_t": need - got}, exclude,
                                                      transport_mult=p["transport_multiplier"], yield_factor=p["yield_factor"])
            for r in rejected:
                if r.get("quality_status") in ("fail", "blocked") and r["batch_id"] in bad and r["batch_id"] not in prevented:
                    prevented.add(r["batch_id"])
                    _log(ctx, m, "blocked", d, byid[r["batch_id"]], byid[r["batch_id"]]["available_t"],
                         "{need}: {t:.1f} t of {mat} from {sup} was blocked before dispatch. Its quality report shows it is off-spec.")
            t0 = time.perf_counter()
            res = engine.optimize(cands, need - got)
            solve_h = (time.perf_counter() - t0) / 3600
            cmap = {c["batch_id"]: c for c in cands}
            disrupted = slipped = False
            for a in res["allocations"]:
                byid[a["batch_id"]]["available_t"] -= a["input_t"]
                if a["batch_id"] in cancels:
                    _log(ctx, m, "cancel", d, byid[a["batch_id"]], a["output_t"],
                         "{need}: {sup} cancelled its {mat}. EcoLoop re-planned automatically and sent the new plan for approval.")
                    m["disruptions"] += 1
                    exclude.add(a["batch_id"])
                    disrupted = True
                    continue
                cost += _cost(cmap[a["batch_id"]], a["input_t"])
                if a["batch_id"] in bad:  # slipped through (no lab evidence)
                    _log(ctx, m, "reject", d, byid[a["batch_id"]], a["output_t"],
                         "{need}: {mat} from {sup} had no lab report and was rejected at {buyer}'s gate. EcoLoop re-planned.")
                    m["invalid_tx"] += 1
                    m["invalid_t"] += a["output_t"]
                    exclude.add(a["batch_id"])
                    slipped = True
                    continue
                got += a["output_t"]
                _log(ctx, m, "ok", d, byid[a["batch_id"]], a["output_t"])
            if disrupted:
                m["recovery_hours"].append(solve_h + p["approval_hours"])
            if got >= need - 1e-6 or not (disrupted or slipped):  # re-plan after a cancellation or a gate rejection
                break
        m["fulfilled_t"] += got
        m["cost"] += cost
        per.append({"demand_id": d["demand_id"], "material": d["material"], "demand_t": d["quantity_t"], "fulfilled_t": round(got, 2)})
    m["prevented"] = len(prevented)
    return m, per


def _metrics(m):
    dem = m["demand_t"] or 1
    rh = m["recovery_hours"]
    return {"demand_t": round(m["demand_t"], 2), "fulfilled_t": round(m["fulfilled_t"], 2),
            "demand_fulfillment_pct": round(m["fulfilled_t"] / dem * 100, 1),
            "unfulfilled_t": round(max(m["demand_t"] - m["fulfilled_t"], 0), 2),
            "total_procurement_cost_inr": round(m["cost"]),
            "cost_per_usable_t_inr": round(m["cost"] / m["fulfilled_t"]) if m["fulfilled_t"] > 0 else None,
            "usable_recovery_t": round(m["fulfilled_t"], 2),
            "invalid_transactions": m["invalid_tx"], "invalid_tonnes": round(m["invalid_t"], 2),
            "invalid_prevented": m.get("prevented", 0), "disruptions": m["disruptions"],
            "avg_recovery_hours": round(sum(rh) / len(rh), 2) if rh else None,
            "events_total": len(m.get("events", [])), "events": m.get("events", [])[:12],
            "shipments": m.get("shipments", [])[:120]}


def simulate(base: engine.Context, demands: list[dict], params: dict | None = None) -> dict:
    p = {**DEFAULTS, **{k: v for k, v in (params or {}).items() if v is not None}}
    for k in ("supply_factor", "demand_factor", "transport_multiplier", "yield_factor"):
        p[k] = max(0.1, min(float(p[k]), 5.0))
    for k in ("cancellation_rate", "quality_rejection_rate"):
        p[k] = max(0.0, min(float(p[k]), 0.9))
    t0 = time.perf_counter()
    ctx_a, ds = _scenario(base, demands, p, random.Random(int(p["seed"])))
    ctx_b = copy.deepcopy(ctx_a)
    a, per_a = run_baseline(ctx_a, ds, p)
    b, per_b = run_ecoloop(ctx_b, ds, p)
    return {"params": p, "baseline": _metrics(a), "ecoloop": _metrics(b),
            "per_demand": [{**x, "baseline_t": x["fulfilled_t"], "ecoloop_t": y["fulfilled_t"]} for x, y in zip(per_a, sorted(per_b, key=lambda r: [q["demand_id"] for q in per_a].index(r["demand_id"])))],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            "assumptions": [
                "Baseline: nearest compatible supplier first, conventional route only, no substitutes, no pre-dispatch quality check.",
                "Baseline cancellations are re-sourced manually; each supplier contacted costs 'manual_contact_hours'.",
                "EcoLoop plans the hardest-to-supply orders first, then re-plans after a cancellation or a rejected load (up to 4 rounds).",
                "EcoLoop recovery time = measured OR-Tools re-optimisation time + 'approval_hours' for renewed human approval.",
                "Baseline loads without a mandatory quality certificate (e.g. metals, food-grade rPET) are refused at the buyer's gate and count as invalid transactions.",
                "Off-spec batches are only caught upfront when a lab report exists; unverified off-spec batches can still slip through.",
                "All entities, prices and qualities are synthetic seed data (Data/seed).",
            ]}
