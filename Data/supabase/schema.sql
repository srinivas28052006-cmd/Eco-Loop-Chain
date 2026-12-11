-- EcoLoopChain schema for Supabase (Postgres + pgvector).
-- Run once in the Supabase SQL Editor. The app also creates these tables automatically
-- on first start when DATABASE_URL points at Supabase, and seeds them from Data/seed/*.csv.

create extension if not exists vector;

-- ---------------------------------------------------------------- knowledge base (RAG)
create table if not exists knowledge_chunks (
  chunk_id text primary key,
  source text not null,
  category text,
  industrial_sector text,
  material_tags jsonb,
  country text,
  single_score text,
  page integer,
  reference text,
  text text not null,
  embedding vector(384)
);
create index if not exists idx_knowledge_chunks_embedding
  on knowledge_chunks using ivfflat (embedding vector_cosine_ops) with (lists = 20);

-- ---------------------------------------------------------------- reference data (synthetic seed)
create table if not exists factories (factory_id text primary key, name text, sector text, city text,
  lat double precision, lon double precision, typical_wastes text, is_synthetic boolean default true);
create table if not exists manufacturers (manufacturer_id text primary key, name text, sector text, city text,
  lat double precision, lon double precision, primary_need text, is_synthetic boolean default true);
create table if not exists facilities (facility_id text primary key, name text, facility_type text, processes text,
  capacity_t_per_day double precision, city text, lat double precision, lon double precision, is_synthetic boolean default true);
create table if not exists quality_standards (material text primary key, category text, max_contamination_pct double precision,
  max_moisture_pct double precision, mandatory_evidence boolean, reference text, is_synthetic boolean default true);
create table if not exists market_prices (material text primary key, category text, secondary_price_inr_per_t double precision,
  virgin_price_inr_per_t double precision, is_synthetic boolean default true);
create table if not exists compatibility (required_material text, acceptable_material text, relation text,
  requires_approval boolean, notes text, is_synthetic boolean default true, primary key (required_material, acceptable_material));
create table if not exists transformation_rules (rule_id text primary key, from_material text, to_material text, process text,
  facility_type text, yield_pct double precision, processing_cost_inr_per_t double precision, category text, evidence text,
  is_synthetic boolean default true);

-- ---------------------------------------------------------------- operational data
create table if not exists batches (batch_id text primary key, factory_id text references factories(factory_id), material text,
  category text, quantity_t double precision, available_t double precision check (available_t >= -0.001),
  contamination_pct double precision, moisture_pct double precision, verification_status text, quality_report_id text,
  price_inr_per_t double precision, status text, image_path text, ai_category text, ai_confidence double precision,
  is_synthetic boolean default false, created_at text);
create table if not exists quality_reports (report_id text primary key, batch_id text, lab text, contamination_pct double precision,
  moisture_pct double precision, report_date text, verified boolean, raw_text text, extracted_by text, is_synthetic boolean default false);
create table if not exists demands (demand_id text primary key, manufacturer_id text references manufacturers(manufacturer_id),
  material text, quantity_t double precision, max_distance_km double precision, max_price_inr_per_t double precision,
  deadline_days integer, status text, raw_text text, parsed_by text, is_synthetic boolean default false, created_at text);
create table if not exists plans (plan_id text primary key, demand_id text references demands(demand_id), status text, strategy text,
  rank integer, total_output_t double precision, total_cost_inr double precision, cost_per_t double precision,
  fulfillment_pct double precision, viable boolean, explanation text, parent_plan_id text, buyer_approved boolean default false,
  created_at text);
create table if not exists allocations (alloc_id text primary key, plan_id text references plans(plan_id), batch_id text,
  factory_id text, input_t double precision, output_t double precision, pathway text, route text, material_cost double precision,
  transport_cost double precision, processing_cost double precision, distance_km double precision,
  seller_approved boolean default false, quality_status text, substitution boolean default false, status text);
create table if not exists passports (passport_id text primary key, plan_id text, alloc_id text, batch_id text, status text,
  created_at text, delivered_at text, accepted_by text, history text);
create table if not exists transactions (transaction_id text primary key, batch_id text, manufacturer_id text, material text,
  quantity_t double precision, value_inr double precision, co2_avoided_t double precision, status text, date text,
  plan_id text, is_synthetic boolean default false);
create table if not exists audit_log (log_id text primary key, ts text, actor text, action text, entity text, entity_id text,
  ai_involved boolean, provenance text, summary text, details text);

create index if not exists idx_alloc_plan on allocations(plan_id);
create index if not exists idx_alloc_batch on allocations(batch_id);
create index if not exists idx_plans_demand on plans(demand_id);
create index if not exists idx_audit_entity on audit_log(entity_id);
create index if not exists idx_audit_ts on audit_log(ts desc);

-- Atomic reservation (the app uses the same conditional UPDATE inside one transaction).
create or replace function reserve_batch(p_batch text, p_qty double precision) returns boolean
language plpgsql as $$
begin
  update batches set available_t = available_t - p_qty
   where batch_id = p_batch and status = 'available' and available_t >= p_qty - 0.0001;
  return found;
end $$;
