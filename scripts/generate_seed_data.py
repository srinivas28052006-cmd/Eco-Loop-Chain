"""Generate the 11 SYNTHETIC internal datasets used by EcoLoopChain.

Every row is synthetic (is_synthetic=True). Locations are real Indian industrial
hubs around Bengaluru / Hosur / Chennai / Coimbatore so the Leaflet map looks right,
but company names, quantities, qualities and prices are invented for the demo.

Run:  python scripts/generate_seed_data.py
"""
import csv
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "Data" / "seed"
OUT.mkdir(parents=True, exist_ok=True)
rng = random.Random(42)

HUBS = {
    "Peenya, Bengaluru": (13.0285, 77.5197),
    "Bommasandra, Bengaluru": (12.8166, 77.6950),
    "Whitefield, Bengaluru": (12.9698, 77.7500),
    "Hosur": (12.7409, 77.8253),
    "Tumakuru": (13.3379, 77.1173),
    "Mysuru": (12.2958, 76.6394),
    "Sriperumbudur": (12.9675, 79.9419),
    "Ambattur, Chennai": (13.1143, 80.1548),
    "Coimbatore": (11.0168, 76.9558),
    "Tiruppur": (11.1085, 77.3411),
    "Kolar": (13.1360, 78.1290),
    "Ramanagara": (12.7150, 77.2810),
}


def jitter(lat, lon):
    return round(lat + rng.uniform(-0.03, 0.03), 5), round(lon + rng.uniform(-0.03, 0.03), 5)


def write(name, rows):
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


# ---------------------------------------------------------------- materials
# (material, category, kind) kind: waste | intermediate | product
MATERIALS = [
    ("PET bottle scrap", "Plastic", "waste"),
    ("Sorted PET bales", "Plastic", "intermediate"),
    ("Washed PET flakes", "Plastic", "intermediate"),
    ("rPET pellets (food-grade)", "Plastic", "product"),
    ("rPET pellets (fibre-grade)", "Plastic", "product"),
    ("HDPE drum scrap", "Plastic", "waste"),
    ("HDPE regrind", "Plastic", "product"),
    ("Mixed LDPE film", "Plastic", "waste"),
    ("LDPE agglomerate", "Plastic", "product"),
    ("Aluminium turnings", "Metal", "waste"),
    ("Aluminium briquettes", "Metal", "intermediate"),
    ("Secondary aluminium ingot", "Metal", "product"),
    ("Steel offcuts", "Metal", "waste"),
    ("Shredded steel scrap", "Metal", "product"),
    ("Copper wire scrap", "Metal", "waste"),
    ("Copper granules", "Metal", "product"),
    ("Cotton cutting waste", "Textile", "waste"),
    ("Opened cotton fibre", "Textile", "intermediate"),
    ("Recycled cotton yarn", "Textile", "product"),
    ("Polyester fabric waste", "Textile", "waste"),
    ("Recycled polyester fibre", "Textile", "product"),
    ("Corrugated cardboard (OCC)", "Paper and cardboard", "waste"),
    ("Baled OCC", "Paper and cardboard", "intermediate"),
    ("Recycled kraft pulp", "Paper and cardboard", "product"),
    ("Mixed office paper", "Paper and cardboard", "waste"),
    ("Deinked pulp", "Paper and cardboard", "product"),
    ("Pallet wood waste", "Wood", "waste"),
    ("Wood chips", "Wood", "intermediate"),
    ("Particle board feedstock", "Wood", "product"),
    ("Sawdust", "Wood", "waste"),
    ("Wood pellets", "Wood", "product"),
]
CAT = {m: c for m, c, _ in MATERIALS}
KIND = {m: k for m, _, k in MATERIALS}

# ---------------------------------------------------- transformation rules
# from, to, process, facility_type, yield, cost INR/t input, evidence
RULES = [
    ("PET bottle scrap", "Sorted PET bales", "sorting", "sorting", 0.88, 1800, "simulated"),
    ("Sorted PET bales", "Washed PET flakes", "hot washing & flaking", "washing", 0.82, 6500, "documented"),
    ("Washed PET flakes", "rPET pellets (food-grade)", "SSP decontamination & pelletizing", "pelletizing", 0.93, 14000, "documented"),
    ("Washed PET flakes", "rPET pellets (fibre-grade)", "extrusion pelletizing", "pelletizing", 0.95, 7000, "simulated"),
    ("PET bottle scrap", "Recycled polyester fibre", "flake-to-fibre spinning", "spinning", 0.70, 16000, "documented"),
    ("HDPE drum scrap", "HDPE regrind", "shredding & washing", "washing", 0.90, 4200, "simulated"),
    ("Mixed LDPE film", "LDPE agglomerate", "agglomeration", "pelletizing", 0.78, 5200, "simulated"),
    ("Aluminium turnings", "Aluminium briquettes", "de-oiling & briquetting", "briquetting", 0.94, 3500, "documented"),
    ("Aluminium briquettes", "Secondary aluminium ingot", "remelting & alloying", "smelting", 0.90, 18000, "documented"),
    ("Steel offcuts", "Shredded steel scrap", "shearing & shredding", "shredding", 0.97, 1500, "documented"),
    ("Copper wire scrap", "Copper granules", "granulation & separation", "granulation", 0.92, 9000, "documented"),
    ("Cotton cutting waste", "Opened cotton fibre", "garnetting / opening", "textile_recycling", 0.85, 5000, "documented"),
    ("Opened cotton fibre", "Recycled cotton yarn", "open-end spinning", "spinning", 0.80, 11000, "documented"),
    ("Polyester fabric waste", "Recycled polyester fibre", "shredding & melt spinning", "spinning", 0.72, 15000, "simulated"),
    ("Corrugated cardboard (OCC)", "Baled OCC", "sorting & baling", "sorting", 0.95, 900, "documented"),
    ("Baled OCC", "Recycled kraft pulp", "repulping & screening", "pulping", 0.85, 6000, "documented"),
    ("Mixed office paper", "Deinked pulp", "deinking", "pulping", 0.75, 7500, "documented"),
    ("Pallet wood waste", "Wood chips", "de-nailing & chipping", "shredding", 0.90, 1200, "simulated"),
    ("Wood chips", "Particle board feedstock", "drying & screening", "wood_processing", 0.88, 2200, "documented"),
    ("Sawdust", "Wood pellets", "drying & pelletizing", "wood_processing", 0.85, 3000, "documented"),
    ("Sawdust", "Particle board feedstock", "screening", "wood_processing", 0.92, 1500, "simulated"),
]
write("material_transformation_rules.csv", [
    {"rule_id": f"TR{i+1:03d}", "from_material": a, "to_material": b, "process": p,
     "facility_type": ft, "yield_pct": round(y * 100, 1), "processing_cost_inr_per_t": c,
     "category": CAT[a], "evidence": ev, "is_synthetic": True}
    for i, (a, b, p, ft, y, c, ev) in enumerate(RULES)
])

# -------------------------------------------------------- market prices
PRICES = {  # INR per tonne (secondary) , virgin equivalent
    "PET bottle scrap": (28000, None), "Sorted PET bales": (36000, None), "Washed PET flakes": (62000, None),
    "rPET pellets (food-grade)": (115000, 130000), "rPET pellets (fibre-grade)": (88000, 105000),
    "HDPE drum scrap": (30000, None), "HDPE regrind": (58000, 98000), "Mixed LDPE film": (14000, None),
    "LDPE agglomerate": (48000, 95000), "Aluminium turnings": (115000, None), "Aluminium briquettes": (135000, None),
    "Secondary aluminium ingot": (185000, 235000), "Steel offcuts": (32000, None), "Shredded steel scrap": (36000, 52000),
    "Copper wire scrap": (640000, None), "Copper granules": (720000, 820000), "Cotton cutting waste": (22000, None),
    "Opened cotton fibre": (45000, None), "Recycled cotton yarn": (120000, 165000), "Polyester fabric waste": (12000, None),
    "Recycled polyester fibre": (82000, 110000), "Corrugated cardboard (OCC)": (14000, None), "Baled OCC": (17000, None),
    "Recycled kraft pulp": (34000, 52000), "Mixed office paper": (16000, None), "Deinked pulp": (42000, 60000),
    "Pallet wood waste": (3000, None), "Wood chips": (5500, None), "Particle board feedstock": (8000, 12500),
    "Sawdust": (2500, None), "Wood pellets": (9000, 11000),
}
write("market_prices.csv", [
    {"material": m, "category": CAT[m], "secondary_price_inr_per_t": p,
     "virgin_price_inr_per_t": v if v else "", "is_synthetic": True}
    for m, (p, v) in PRICES.items()
])

# ------------------------------------------------------- quality standards
QS = {
    "Plastic": (3.0, 2.0, "ReMA/ISRI 2026 Plastic specifications (PET/HDPE bale guidance)"),
    "Metal": (2.0, 1.0, "ReMA/ISRI 2026 Nonferrous & Ferrous specifications"),
    "Textile": (5.0, 8.0, "SYMBA IS v3.0 textile reuse cases (synthetic threshold)"),
    "Paper and cardboard": (5.0, 12.0, "ReMA/ISRI 2026 Paper Stock specifications (OCC grade)"),
    "Wood": (4.0, 15.0, "SYMBA IS v3.0 wood/biomass cases (synthetic threshold)"),
}
STRICT = {"rPET pellets (food-grade)": (0.5, 0.5), "Copper granules": (1.0, 0.5), "Recycled cotton yarn": (3.0, 8.0)}
qs_rows = []
for m, c, k in MATERIALS:
    mc, mm, ref = QS[c]
    if m in STRICT:
        mc, mm = STRICT[m]
    qs_rows.append({"material": m, "category": c, "max_contamination_pct": mc, "max_moisture_pct": mm,
                    "mandatory_evidence": m in STRICT or c == "Metal",
                    "reference": ref, "is_synthetic": True})
write("quality_standards.csv", qs_rows)

# ---------------------------------------------------------- compatibility
COMPAT = [
    ("rPET pellets (fibre-grade)", "rPET pellets (food-grade)", "substitute", True, "Food-grade can always serve fibre use (over-spec)."),
    ("Recycled polyester fibre", "rPET pellets (fibre-grade)", "substitute", True, "Pellets can be spun on site."),
    ("HDPE regrind", "LDPE agglomerate", "substitute", True, "Only for non-structural moulded parts."),
    ("Particle board feedstock", "Wood chips", "substitute", True, "Requires in-house screening."),
    ("Recycled kraft pulp", "Deinked pulp", "substitute", True, "Lower strength, acceptable for liner."),
    ("Shredded steel scrap", "Steel offcuts", "substitute", False, "Offcuts accepted directly by EAF."),
    ("Secondary aluminium ingot", "Aluminium briquettes", "substitute", True, "Only if buyer has melting furnace."),
]
compat_rows = [{"required_material": m, "acceptable_material": m, "relation": "direct",
                "requires_approval": False, "notes": "Exact match", "is_synthetic": True} for m, _, _ in MATERIALS]
compat_rows += [{"required_material": a, "acceptable_material": b, "relation": r, "requires_approval": ap,
                 "notes": n, "is_synthetic": True} for a, b, r, ap, n in COMPAT]
write("material_compatibility.csv", compat_rows)

# ---------------------------------------------------------- factories
FACT_TEMPLATES = [
    ("Bottling", ["PET bottle scrap", "HDPE drum scrap", "Corrugated cardboard (OCC)"]),
    ("Auto components", ["Aluminium turnings", "Steel offcuts", "Pallet wood waste"]),
    ("Garments", ["Cotton cutting waste", "Polyester fabric waste", "Corrugated cardboard (OCC)"]),
    ("Electrical cables", ["Copper wire scrap", "Mixed LDPE film", "Pallet wood waste"]),
    ("Furniture", ["Sawdust", "Pallet wood waste", "Mixed LDPE film"]),
    ("FMCG packaging", ["Mixed LDPE film", "Corrugated cardboard (OCC)", "PET bottle scrap"]),
    ("IT services campus", ["Mixed office paper", "Corrugated cardboard (OCC)"]),
    ("Chemical drums", ["HDPE drum scrap", "Steel offcuts"]),
]
hubs = list(HUBS.items())
factories = []
for i in range(16):
    sector, wastes = FACT_TEMPLATES[i % len(FACT_TEMPLATES)]
    city, (la, lo) = hubs[i % len(hubs)]
    lat, lon = jitter(la, lo)
    factories.append({"factory_id": f"F{i+1:03d}", "name": f"{city.split(',')[0]} {sector} Works {i+1}",
                      "sector": sector, "city": city, "lat": lat, "lon": lon,
                      "typical_wastes": "|".join(wastes), "is_synthetic": True})
for k in range(3):  # collector cooperatives also register (aggregated) material as suppliers
    city, (la, lo) = hubs[(k * 4 + 1) % len(hubs)]
    lat, lon = jitter(la, lo)
    factories.append({"factory_id": f"C{k+1:03d}", "name": f"{city.split(',')[0]} Kabadi Collectors Coop",
                      "sector": "Collection", "city": city, "lat": lat, "lon": lon,
                      "typical_wastes": "PET bottle scrap|Corrugated cardboard (OCC)|Mixed office paper", "is_synthetic": True})
write("factories.csv", factories)

# ---------------------------------------------------------- manufacturers
MANU = [
    ("Beverage packaging", "rPET pellets (food-grade)"), ("Polyester yarn", "Recycled polyester fibre"),
    ("Strapping & sheet", "rPET pellets (fibre-grade)"), ("Pipe & moulding", "HDPE regrind"),
    ("Die casting", "Secondary aluminium ingot"), ("Steel mini-mill", "Shredded steel scrap"),
    ("Wire & cable", "Copper granules"), ("Home textiles", "Recycled cotton yarn"),
    ("Corrugated boxes", "Recycled kraft pulp"), ("Tissue & writing paper", "Deinked pulp"),
    ("Panel boards", "Particle board feedstock"), ("Biomass boilers", "Wood pellets"),
    ("Garbage bags", "LDPE agglomerate"),
]
manufacturers = []
for i, (sector, need) in enumerate(MANU):
    city, (la, lo) = hubs[(i * 5 + 3) % len(hubs)]
    lat, lon = jitter(la, lo)
    manufacturers.append({"manufacturer_id": f"M{i+1:03d}", "name": f"{city.split(',')[0]} {sector} Ltd",
                          "sector": sector, "city": city, "lat": lat, "lon": lon,
                          "primary_need": need, "is_synthetic": True})
write("manufacturers.csv", manufacturers)

# ---------------------------------------------------- processing facilities
FT = sorted({r[3] for r in RULES})
facilities = []
fid = 1
for ft in FT:
    for k in range(2):
        city, (la, lo) = hubs[(fid * 7) % len(hubs)]
        lat, lon = jitter(la, lo)
        procs = sorted({r[2] for r in RULES if r[3] == ft})
        facilities.append({"facility_id": f"P{fid:03d}", "name": f"{city.split(',')[0]} {ft.replace('_', ' ').title()} Hub",
                           "facility_type": ft, "processes": "|".join(procs), "capacity_t_per_day": rng.choice([20, 40, 60, 100]),
                           "city": city, "lat": lat, "lon": lon, "is_synthetic": True})
        fid += 1
write("processing_facilities.csv", facilities)

# --------------------------------------------- waste inventory + quality reports
VER = ["independently verified", "self-reported", "AI-estimated"]
inventory, reports = [], []
b = 1
for f in factories:
    for w in f["typical_wastes"].split("|"):
        for _ in range(rng.choice([1, 1, 2])):
            q = round(rng.uniform(2, 30), 1)
            mc_lim, mm_lim = next((r["max_contamination_pct"], r["max_moisture_pct"]) for r in qs_rows if r["material"] == w)
            bad = rng.random() < 0.15
            cont = round(rng.uniform(mc_lim * 1.2, mc_lim * 2.5) if bad else rng.uniform(0.2, mc_lim * 0.9), 2)
            moist = round(rng.uniform(0.1, mm_lim * 0.9), 2)
            ver = rng.choices(VER, weights=[0.55, 0.35, 0.10])[0]
            rid = ""
            if ver != "AI-estimated":
                rid = f"QR{b:04d}"
                reports.append({"report_id": rid, "batch_id": f"B{b:04d}", "lab": rng.choice(["NABL Lab Bengaluru", "SGS Chennai", "In-house QC"]) if ver == "independently verified" else "Self declaration",
                                "contamination_pct": cont, "moisture_pct": moist,
                                "report_date": f"2026-{rng.randint(8, 11):02d}-{rng.randint(1, 28):02d}",
                                "verified": ver == "independently verified", "is_synthetic": True})
            price = round(PRICES[w][0] * rng.uniform(0.85, 1.1), -2)
            inventory.append({"batch_id": f"B{b:04d}", "factory_id": f["factory_id"], "material": w, "category": CAT[w],
                              "quantity_t": q, "available_t": q, "contamination_pct": cont, "moisture_pct": moist,
                              "verification_status": ver, "quality_report_id": rid, "price_inr_per_t": price,
                              "status": "available", "is_synthetic": True})
            b += 1
write("waste_inventory.csv", inventory)
write("quality_reports.csv", reports)

# ------------------------------------------------------- manufacturer demand
demand = []
for i, m in enumerate(manufacturers):
    demand.append({"demand_id": f"D{i+1:03d}", "manufacturer_id": m["manufacturer_id"], "material": m["primary_need"],
                   "quantity_t": rng.choice([5, 8, 10, 15, 20]), "max_distance_km": rng.choice([150, 250, 400]),
                   "max_price_inr_per_t": round(PRICES[m["primary_need"]][0] * 1.15, -2),
                   "deadline_days": rng.choice([7, 14, 21]), "status": "open", "is_synthetic": True})
write("manufacturer_demand.csv", demand)

# --------------------------------------------------------- past transactions
tx = []
for i in range(25):
    inv = rng.choice(inventory)
    same_cat = [m for m in manufacturers if CAT[m["primary_need"]] == inv["category"]]
    m = rng.choice(same_cat or manufacturers)
    qty = round(rng.uniform(1, 10), 1)
    tx.append({"transaction_id": f"T{i+1:04d}", "batch_id": inv["batch_id"], "manufacturer_id": m["manufacturer_id"],
               "material": inv["material"], "quantity_t": qty, "value_inr": round(qty * inv["price_inr_per_t"]),
               "co2_avoided_t": round(qty * rng.uniform(0.8, 2.5), 2), "status": "delivered",
               "date": f"2026-{rng.randint(6, 11):02d}-{rng.randint(1, 28):02d}", "is_synthetic": True})
write("transactions.csv", tx)
print("Done ->", OUT)
