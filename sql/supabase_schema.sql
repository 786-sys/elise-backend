-- Elise AI schema for Supabase PostgreSQL.
-- IDs/timestamps remain TEXT in this starter so SQLite data can be migrated 1:1.
-- Before public deployment, create tenant_id columns and design RLS for each tenant.
create extension if not exists pgcrypto;
create extension if not exists vector;

create table if not exists public.customers (
  id text primary key,
  display_name text,
  created_at text not null
);

create table if not exists public.contact_points (
  id text primary key,
  customer_id text not null references public.customers(id) on delete cascade,
  contact_type text not null check (contact_type in ('phone','email')),
  value_normalized text not null unique,
  created_at text not null
);

create table if not exists public.conversations (
  id text primary key,
  customer_id text not null references public.customers(id) on delete cascade,
  status text not null default 'open',
  created_at text not null,
  updated_at text not null
);
create index if not exists conversations_customer_updated_idx on public.conversations(customer_id, updated_at desc);

create table if not exists public.messages (
  id text primary key,
  conversation_id text not null references public.conversations(id) on delete cascade,
  channel text not null check (channel in ('voice','sms','email')),
  direction text not null check (direction in ('inbound','outbound')),
  body text not null,
  subject text,
  external_message_id text,
  created_at text not null
);
create index if not exists messages_conversation_created_idx on public.messages(conversation_id, created_at);
create unique index if not exists messages_external_id_idx on public.messages(external_message_id) where external_message_id is not null;

create table if not exists public.appointments (
  id text primary key,
  customer_id text not null references public.customers(id),
  conversation_id text not null references public.conversations(id),
  starts_at text not null,
  purpose text not null default 'property_visit',
  status text not null default 'confirmed',
  resource_key text not null default 'general',
  created_at text not null
);
-- A resource cannot be double-booked; cancelled/completed bookings do not block a slot.
create unique index if not exists appointments_confirmed_resource_slot_idx
  on public.appointments(resource_key, starts_at) where status = 'confirmed';

create table if not exists public.crm_leads (
  customer_id text primary key references public.customers(id) on delete cascade,
  full_name text not null,
  email text,
  phone text,
  preferred_bedrooms integer,
  budget_min integer,
  budget_max integer,
  preferred_locality text,
  source text not null default 'AI inbound',
  stage text not null default 'new',
  priority text not null default 'medium',
  lead_score integer not null default 30 check (lead_score between 0 and 100),
  assigned_to text not null default 'Unassigned',
  notes text,
  created_at text not null,
  updated_at text not null,
  last_contacted_at text
);
create index if not exists crm_leads_stage_idx on public.crm_leads(stage);

create table if not exists public.crm_customer_preferences (
  customer_id text primary key references public.customers(id) on delete cascade,
  preferred_bedrooms integer,
  budget_amount bigint,
  budget_currency text,
  budget_type text,
  preferred_locality text,
  furnishing_preference text,
  updated_at text not null
);

create table if not exists public.crm_properties (
  id text primary key,
  name text not null,
  locality text not null,
  address text not null,
  property_type text not null default 'Residential',
  total_units integer not null default 0,
  description text,
  created_at text not null
);

create table if not exists public.crm_units (
  id text primary key,
  property_id text not null references public.crm_properties(id) on delete cascade,
  unit_code text not null,
  bedrooms integer not null,
  bathrooms integer not null,
  area_sqft integer not null,
  monthly_rent integer not null,
  availability text not null check (availability in ('available','reserved','occupied','maintenance')),
  floor_number integer,
  unique(property_id, unit_code)
);

create table if not exists public.crm_activities (
  id text primary key,
  customer_id text not null references public.customers(id) on delete cascade,
  channel text not null,
  activity_type text not null,
  subject text not null,
  summary text not null,
  created_at text not null
);
create index if not exists crm_activities_customer_created_idx on public.crm_activities(customer_id, created_at desc);

create table if not exists public.crm_tasks (
  id text primary key,
  customer_id text references public.customers(id) on delete set null,
  title text not null,
  due_at text not null,
  status text not null default 'open' check (status in ('open','in_progress','completed','cancelled')),
  priority text not null default 'medium' check (priority in ('low','medium','high')),
  assigned_to text not null default 'Unassigned',
  created_at text not null
);

create table if not exists public.crm_appointments (
  id text primary key,
  booking_id text unique,
  customer_id text not null references public.customers(id) on delete cascade,
  property_id text references public.crm_properties(id),
  unit_id text references public.crm_units(id),
  starts_at text not null,
  status text not null default 'confirmed',
  assigned_to text not null default 'Leasing Team',
  purpose text not null default 'Property tour',
  source text not null default 'CRM demo',
  notes text,
  created_at text not null
);

-- pgvector-backed RAG. Embeddings use BAAI/bge-small-en-v1.5 (384 dimensions).
create table if not exists public.knowledge_chunks (
  id text primary key,
  source text not null,
  chunk_index integer not null,
  text text not null,
  embedding vector(384),
  created_at text not null,
  unique(source, chunk_index)
);
create index if not exists knowledge_chunks_embedding_hnsw_idx
  on public.knowledge_chunks using hnsw (embedding vector_cosine_ops);

-- Keep tables private to server-side service credentials until tenant-aware RLS policies exist.
