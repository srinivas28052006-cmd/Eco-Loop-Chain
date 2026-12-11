"""Portable storage layer: SQLite locally, Supabase Postgres when DATABASE_URL is set.

All writes that touch inventory go through a single transaction with a conditional
UPDATE (available_t >= qty), so two plans can never reserve the same tonnes.
"""
import csv
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app import config

DDL = [
    """CREATE TABLE IF NOT EXISTS factories (factory_id TEXT PRIMARY KEY, name TEXT, sector TEXT, city TEXT,
        lat DOUBLE PRECISION, lon DOUBLE PRECISION, typical_wastes TEXT, is_synthetic BOOLEAN DEFAULT TRUE)""",
    """CREATE TABLE IF NOT EXISTS manufacturers (manufacturer_id TEXT PRIMARY KEY, name TEXT, sector TEXT, city TEXT,
        lat DOUBLE PRECISION, lon DOUBLE PRECISION, primary_need TEXT, is_synthetic BOOLEAN DEFAULT TRUE)""",
    """CREATE TABLE IF NOT EXISTS facilities (facility_id TEXT PRIMARY KEY, name TEXT, facility_type TEXT, processes TEXT,
        capacity_t_per_day DOUBLE PRECISION, city TEXT, lat DOUBLE PRECISION, lon DOUBLE PRECISION, is_synthetic BOOLEAN DEFAULT TRUE)""",
    """CREATE TABLE IF NOT EXISTS batches (batch_id TEXT PRIMARY KEY, factory_id TEXT, material TEXT, category TEXT,
        quantity_t DOUBLE PRECISION, available_t DOUBLE PRECISION, contamination_pct DOUBLE PRECISION, moisture_pct DOUBLE PRECISION,
        verification_status TEXT, quality_report_id TEXT, price_inr_per_t DOUBLE PRECISION, status TEXT,
        image_path TEXT, ai_category TEXT, ai_confidence DOUBLE PRECISION, is_synthetic BOOLEAN DEFAULT FALSE, created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS quality_reports (report_id TEXT PRIMARY KEY, batch_id TEXT, lab TEXT,
        contamination_pct DOUBLE PRECISION, moisture_pct DOUBLE PRECISION, report_date TEXT, verified BOOLEAN,
        raw_text TEXT, extracted_by TEXT, is_synthetic BOOLEAN DEFAULT FALSE)""",
    """CREATE TABLE IF NOT EXISTS quality_standards (material TEXT PRIMARY KEY, category TEXT, max_contamination_pct DOUBLE PRECISION,
        max_moisture_pct DOUBLE PRECISION, mandatory_evidence BOOLEAN, reference TEXT, is_synthetic BOOLEAN DEFAULT TRUE)""",
    """CREATE TABLE IF NOT EXISTS market_prices (material TEXT PRIMARY KEY, category TEXT, secondary_price_inr_per_t DOUBLE PRECISION,
        virgin_price_inr_per_t DOUBLE PRECISION, is_synthetic BOOLEAN DEFAULT TRUE)""",
    """CREATE TABLE IF NOT EXISTS compatibility (required_material TEXT, acceptable_material TEXT, relation TEXT,
        requires_approval BOOLEAN, notes TEXT, is_synthetic BOOLEAN DEFAULT TRUE, PRIMARY KEY (required_material, acceptable_material))""",
    """CREATE TABLE IF NOT EXISTS transformation_rules (rule_id TEXT PRIMARY KEY, from_material TEXT, to_material TEXT, process TEXT,
        facility_type TEXT, yield_pct DOUBLE PRECISION, processing_cost_inr_per_t DOUBLE PRECISION, category TEXT, evidence TEXT,
        is_synthetic BOOLEAN DEFAULT TRUE)""",
    """CREATE TABLE IF NOT EXISTS demands (demand_id TEXT PRIMARY KEY, manufacturer_id TEXT, material TEXT, quantity_t DOUBLE PRECISION,
        max_distance_km DOUBLE PRECISION, max_price_inr_per_t DOUBLE PRECISION, deadline_days INTEGER, status TEXT, raw_text TEXT,
        parsed_by TEXT, is_synthetic BOOLEAN DEFAULT FALSE, created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS plans (plan_id TEXT PRIMARY KEY, demand_id TEXT, status TEXT, strategy TEXT, rank INTEGER,
        total_output_t DOUBLE PRECISION, total_cost_inr DOUBLE PRECISION, cost_per_t DOUBLE PRECISION, fulfillment_pct DOUBLE PRECISION,
        viable BOOLEAN, explanation TEXT, parent_plan_id TEXT, buyer_approved BOOLEAN DEFAULT FALSE, created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS allocations (alloc_id TEXT PRIMARY KEY, plan_id TEXT, batch_id TEXT, factory_id TEXT, input_t DOUBLE PRECISION,
        output_t DOUBLE PRECISION, pathway TEXT, route TEXT, material_cost DOUBLE PRECISION, transport_cost DOUBLE PRECISION,
        processing_cost DOUBLE PRECISION, distance_km DOUBLE PRECISION, seller_approved BOOLEAN DEFAULT FALSE, quality_status TEXT,
        substitution BOOLEAN DEFAULT FALSE, status TEXT)""",
    """CREATE TABLE IF NOT EXISTS passports (passport_id TEXT PRIMARY KEY, plan_id TEXT, alloc_id TEXT, batch_id TEXT, status TEXT,
        created_at TEXT, delivered_at TEXT, accepted_by TEXT, history TEXT)""",
    """CREATE TABLE IF NOT EXISTS transactions (transaction_id TEXT PRIMARY KEY, batch_id TEXT, manufacturer_id TEXT, material TEXT,
        quantity_t DOUBLE PRECISION, value_inr DOUBLE PRECISION, co2_avoided_t DOUBLE PRECISION, status TEXT, date TEXT,
        plan_id TEXT, is_synthetic BOOLEAN DEFAULT FALSE)""",
    """CREATE TABLE IF NOT EXISTS pickups (pickup_id TEXT PRIMARY KEY, batch_id TEXT, collector_id TEXT, facility_id TEXT,
        process TEXT, quantity_t DOUBLE PRECISION, distance_km DOUBLE PRECISION, route TEXT, status TEXT, created_at TEXT, updated_at TEXT, history TEXT)""",
    """CREATE TABLE IF NOT EXISTS audit_log (log_id TEXT PRIMARY KEY, ts TEXT, actor TEXT, action TEXT, entity TEXT, entity_id TEXT,
        ai_involved BOOLEAN, provenance TEXT, summary TEXT, details TEXT)""",
]

SEED_MAP = {  # csv file -> (table, column renames)
    "factories.csv": "factories",
    "manufacturers.csv": "manufacturers",
    "processing_facilities.csv": "facilities",
    "waste_inventory.csv": "batches",
    "quality_reports.csv": "quality_reports",
    "quality_standards.csv": "quality_standards",
    "market_prices.csv": "market_prices",
    "material_compatibility.csv": "compatibility",
    "material_transformation_rules.csv": "transformation_rules",
    "manufacturer_demand.csv": "demands",
    "transactions.csv": "transactions",
}

BOOL_COLS = {"is_synthetic", "verified", "mandatory_evidence", "requires_approval", "buyer_approved",
             "seller_approved", "substitution", "viable", "ai_involved"}
NUM_COLS = {"lat", "lon", "capacity_t_per_day", "quantity_t", "available_t", "contamination_pct", "moisture_pct",
            "price_inr_per_t", "max_contamination_pct", "max_moisture_pct", "secondary_price_inr_per_t",
            "virgin_price_inr_per_t", "yield_pct", "processing_cost_inr_per_t", "max_distance_km",
            "max_price_inr_per_t", "value_inr", "co2_avoided_t"}
INT_COLS = {"deadline_days"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def _coerce(col, val):
    if val == "" or val is None:
        return None
    if col in BOOL_COLS:
        return str(val).lower() in ("true", "1", "yes")
    if col in NUM_COLS:
        return float(val)
    if col in INT_COLS:
        return int(float(val))
    return val


class Database:
    def __init__(self, url: str | None = None):
        self.url = url or config.DATABASE_URL
        kwargs = {"pool_pre_ping": True}
        if self.url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        self.engine: Engine = create_engine(self.url, **kwargs)
        self.backend = "supabase-postgres" if self.url.startswith("postgres") else "sqlite"

    # ------------------------------------------------------------ setup
    def init(self, seed: bool = True):
        with self.engine.begin() as c:
            for stmt in DDL:
                c.execute(text(stmt))
        if seed and self.count("factories") == 0:
            self.seed()

    def seed(self):
        for fname, table in SEED_MAP.items():
            path = config.SEED_DIR / fname
            if not path.exists():
                continue
            with open(path, encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            cols = self.columns(table)
            for r in rows:
                rec = {k: _coerce(k, v) for k, v in r.items() if k in cols}
                if table == "batches":
                    rec.setdefault("created_at", now_iso())
                if table == "demands":
                    rec.setdefault("created_at", now_iso())
                self.insert(table, rec)

    def columns(self, table: str) -> set:
        with self.engine.connect() as c:
            if self.backend == "sqlite":
                return {r[1] for r in c.execute(text(f"PRAGMA table_info({table})"))}
            q = text("SELECT column_name FROM information_schema.columns WHERE table_name=:t")
            return {r[0] for r in c.execute(q, {"t": table})}

    # ------------------------------------------------------------ helpers
    def count(self, table: str) -> int:
        with self.engine.connect() as c:
            return c.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() or 0

    def all(self, sql: str, **params) -> list[dict]:
        with self.engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(text(sql), params)]

    def one(self, sql: str, **params) -> dict | None:
        rows = self.all(sql, **params)
        return rows[0] if rows else None

    def execute(self, sql: str, conn=None, **params) -> int:
        if conn is not None:
            return conn.execute(text(sql), params).rowcount
        with self.engine.begin() as c:
            return c.execute(text(sql), params).rowcount

    def insert(self, table: str, rec: dict, conn=None):
        rec = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in rec.items()}
        cols = ", ".join(rec)
        vals = ", ".join(f":{k}" for k in rec)
        return self.execute(f"INSERT INTO {table} ({cols}) VALUES ({vals})", conn=conn, **rec)

    def update(self, table: str, key: str, key_val, changes: dict, conn=None):
        changes = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in changes.items()}
        sets = ", ".join(f"{k} = :{k}" for k in changes)
        return self.execute(f"UPDATE {table} SET {sets} WHERE {key} = :_key", conn=conn, _key=key_val, **changes)

    def get(self, table: str, key: str, val) -> dict | None:
        return self.one(f"SELECT * FROM {table} WHERE {key} = :v", v=val)

    # Reference tables (factories, buyers, standards, prices, rules) are seed data the app never writes.
    # Supabase round-trips cost ~180 ms each, so keep them in memory for a few minutes.
    REF_TTL_S = 300

    def ref(self, table: str) -> list[dict]:
        import time
        cache = self.__dict__.setdefault("_ref_cache", {})
        hit = cache.get(table)
        if hit and time.monotonic() - hit[0] < self.REF_TTL_S:
            return [dict(r) for r in hit[1]]
        rows = self.all(f"SELECT * FROM {table}")
        cache[table] = (time.monotonic(), rows)
        return [dict(r) for r in rows]

    def ref_by(self, table: str, key: str) -> dict:
        return {r[key]: r for r in self.ref(table)}

    # ------------------------------------------------------------ audit
    def audit(self, actor: str, action: str, entity: str, entity_id: str, summary: str,
              details: dict | None = None, ai_involved: bool = False, provenance: str = "deterministic", conn=None):
        rec = {"log_id": new_id("LOG"), "ts": now_iso(), "actor": actor, "action": action, "entity": entity,
               "entity_id": entity_id, "ai_involved": ai_involved, "provenance": provenance,
               "summary": summary, "details": json.dumps(details or {}, default=str)}
        self.insert("audit_log", rec, conn=conn)
        return rec


def loads(val, default=None):
    if val is None or val == "":
        return default
    if isinstance(val, (dict, list)):
        return val
    try:
        return json.loads(val)
    except (TypeError, ValueError):
        return default
