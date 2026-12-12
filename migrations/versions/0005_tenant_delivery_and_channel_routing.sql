-- ELISE AI: tenant-safe identifiers, provider routing and outbound delivery tracking.
-- Apply only after 0004_supabase_auth_multi_tenant.sql.
-- This migration preserves tenant data; it changes uniqueness boundaries to include organization_id.

-- Never silently assign an unscoped insert to the demo organization. The default now
-- reads only the transaction-local tenant context; an unscoped insert fails NOT NULL.
do $migration$
declare
  t text;
begin
  foreach t in array array[
    'customers','contact_points','conversations','messages','appointments',
    'crm_leads','crm_customer_preferences','crm_properties','crm_units',
    'crm_activities','crm_tasks','crm_appointments','knowledge_chunks'
  ] loop
    execute format('alter table public.%I alter column organization_id set default nullif(current_setting(''app.current_organization_id'', true), '''')::uuid', t);
  end loop;
end
$migration$;

-- The external identifiers and business resource slots are scoped to a tenant.
alter table public.contact_points
  drop constraint if exists contact_points_value_normalized_key;
create unique index if not exists contact_points_org_value_uq
  on public.contact_points (organization_id, value_normalized);

drop index if exists public.messages_external_id_idx;
create unique index if not exists messages_org_external_id_uq
  on public.messages (organization_id, external_message_id)
  where external_message_id is not null;

drop index if exists public.appointments_confirmed_resource_slot_idx;
create unique index if not exists appointments_org_resource_slot_uq
  on public.appointments (organization_id, resource_key, starts_at)
  where status = 'confirmed';

alter table public.crm_appointments
  drop constraint if exists crm_appointments_booking_id_key;
create unique index if not exists crm_appointments_org_booking_id_uq
  on public.crm_appointments (organization_id, booking_id)
  where booking_id is not null;

alter table public.knowledge_chunks
  drop constraint if exists knowledge_chunks_source_chunk_index_key;
create unique index if not exists knowledge_chunks_org_source_chunk_uq
  on public.knowledge_chunks (organization_id, source, chunk_index);

-- Delivery state is persisted with the outbound message so repeated inbound events
-- can safely retry a known failed response instead of silently dropping it.
alter table public.messages add column if not exists delivery_status text not null default 'not_applicable';
alter table public.messages add column if not exists provider_message_id text;
alter table public.messages add column if not exists delivery_error text;
alter table public.messages add column if not exists delivery_attempts integer not null default 0;

-- One receiving address/phone belongs to exactly one provider+channel+organization.
create table if not exists public.organization_channel_endpoints (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  provider text not null check (provider in ('twilio','brevo','gmail')),
  channel text not null check (channel in ('sms','email')),
  endpoint text not null,
  active boolean not null default true,
  created_at timestamptz not null default now(),
  constraint organization_channel_endpoint_not_blank check (length(btrim(endpoint)) > 0)
);
create unique index if not exists organization_channel_endpoint_unique_uq
  on public.organization_channel_endpoints (provider, channel, lower(btrim(endpoint)));
create index if not exists organization_channel_endpoint_org_idx
  on public.organization_channel_endpoints (organization_id);

alter table public.organization_channel_endpoints enable row level security;
drop policy if exists organization_channel_endpoints_member_select on public.organization_channel_endpoints;
create policy organization_channel_endpoints_member_select
  on public.organization_channel_endpoints
  for select to authenticated
  using (private.is_org_member(organization_id));
revoke all on public.organization_channel_endpoints from anon, authenticated;
grant select on public.organization_channel_endpoints to authenticated;

-- These delivery values are intentionally constrained to the states used by the app.
do $delivery_check$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'messages_delivery_status_check'
      and conrelid = 'public.messages'::regclass
  ) then
    alter table public.messages
      add constraint messages_delivery_status_check
      check (delivery_status in ('not_applicable','pending','sent','failed','disabled','ready'));
  end if;
end
$delivery_check$;
