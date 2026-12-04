-- Version 0003: persistent structured customer preferences.
-- Apply after the existing CRM schema on Supabase PostgreSQL.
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
