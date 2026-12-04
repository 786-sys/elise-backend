-- Elise AI: Supabase Auth provisioning + role-aware tenant RLS.
-- Apply after sql/supabase_schema.sql. Safe to re-run; does not drop tenant data.
create extension if not exists pgcrypto;
create schema if not exists private;

create table if not exists public.organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  slug text unique,
  owner_user_id uuid references auth.users(id) on delete set null,
  status text not null default 'active' check (status in ('active','suspended','archived')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
alter table public.organizations add column if not exists owner_user_id uuid references auth.users(id) on delete set null;
alter table public.organizations add column if not exists status text not null default 'active';
alter table public.organizations add column if not exists updated_at timestamptz not null default now();

create table if not exists public.organization_members (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null check (role in ('owner','admin','manager','agent','viewer')),
  status text not null default 'active' check (status in ('active','pending','suspended')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id,user_id)
);
alter table public.organization_members add column if not exists updated_at timestamptz not null default now();

create table if not exists public.user_profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  email text,
  display_name text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

insert into public.organizations(id,name,slug)
values ('00000000-0000-4000-8000-000000000001','ELISE AI Demo Workspace','elise-demo')
on conflict (id) do nothing;

do $do$
declare t text;
begin
  foreach t in array array['customers','contact_points','conversations','messages','appointments','crm_leads','crm_customer_preferences','crm_properties','crm_units','crm_activities','crm_tasks','crm_appointments','knowledge_chunks'] loop
    execute format('alter table public.%I add column if not exists organization_id uuid', t);
    execute format('update public.%I set organization_id = %L::uuid where organization_id is null', t, '00000000-0000-4000-8000-000000000001');
    execute format('alter table public.%I alter column organization_id set not null', t);
    if not exists (select 1 from pg_constraint where conname = t || '_organization_id_fkey') then
      execute format('alter table public.%I add constraint %I foreign key (organization_id) references public.organizations(id) on delete cascade', t, t || '_organization_id_fkey');
    end if;
    execute format('alter table public.%I alter column organization_id set default coalesce(nullif(current_setting(''app.current_organization_id'', true), '''')::uuid, %L::uuid)', t, '00000000-0000-4000-8000-000000000001');
  end loop;
end
$do$;

create or replace function private.is_org_member(_organization_id uuid)
returns boolean language sql stable security definer set search_path = '' as $function$
  select exists (
    select 1 from public.organization_members m
    where m.organization_id = _organization_id
      and m.user_id = (select auth.uid())
      and m.status = 'active'
  );
$function$;

create or replace function private.has_org_role(_organization_id uuid, _allowed_roles text[])
returns boolean language sql stable security definer set search_path = '' as $function$
  select exists (
    select 1 from public.organization_members m
    where m.organization_id = _organization_id
      and m.user_id = (select auth.uid())
      and m.status = 'active'
      and m.role = any(_allowed_roles)
  );
$function$;
revoke all on function private.is_org_member(uuid) from public, anon;
revoke all on function private.has_org_role(uuid,text[]) from public, anon;
grant usage on schema private to authenticated;
grant execute on function private.is_org_member(uuid), private.has_org_role(uuid,text[]) to authenticated;

-- Signup creates a tenant owner. The first signup claims the seeded demo workspace,
-- retaining its demo CRM records; subsequent signups receive isolated workspaces.
create or replace function private.handle_new_auth_user()
returns trigger language plpgsql security definer set search_path = '' as $function$
declare
  v_org_id uuid;
  v_requested_name text;
  v_org_name text;
  v_slug text;
begin
  v_requested_name := nullif(pg_catalog.btrim(new.raw_user_meta_data->>'organization_name'), '');
  select o.id into v_org_id
  from public.organizations o
  where o.owner_user_id is null
    and not exists (select 1 from public.organization_members m where m.organization_id = o.id)
  order by o.created_at limit 1 for update;

  if v_org_id is not null then
    update public.organizations
       set owner_user_id = new.id,
           name = coalesce(v_requested_name, name),
           updated_at = pg_catalog.now()
     where id = v_org_id;
  else
    v_org_name := coalesce(v_requested_name, nullif(pg_catalog.split_part(coalesce(new.email,''), '@', 1), ''), 'New');
    if v_requested_name is null then v_org_name := v_org_name || '''s Workspace'; end if;
    v_slug := 'org-' || pg_catalog.substr(pg_catalog.replace(pg_catalog.gen_random_uuid()::text, '-', ''), 1, 20);
    insert into public.organizations(name,slug,owner_user_id,status)
    values (v_org_name,v_slug,new.id,'active') returning id into v_org_id;
  end if;

  insert into public.organization_members(organization_id,user_id,role,status)
  values (v_org_id,new.id,'owner','active')
  on conflict (organization_id,user_id) do nothing;

  insert into public.user_profiles(user_id,email,display_name)
  values (new.id,new.email,coalesce(
    nullif(pg_catalog.btrim(new.raw_user_meta_data->>'full_name'),''),
    nullif(pg_catalog.btrim(new.raw_user_meta_data->>'name'),'')
  ))
  on conflict (user_id) do update set
    email = excluded.email,
    display_name = coalesce(excluded.display_name, public.user_profiles.display_name),
    updated_at = pg_catalog.now();
  return new;
end;
$function$;
revoke all on function private.handle_new_auth_user() from public, anon, authenticated;
drop trigger if exists on_auth_user_created_elise on auth.users;
create trigger on_auth_user_created_elise after insert on auth.users
for each row execute function private.handle_new_auth_user();

alter table public.organizations enable row level security;
alter table public.organization_members enable row level security;
alter table public.user_profiles enable row level security;
drop policy if exists organizations_member_select on public.organizations;
create policy organizations_member_select on public.organizations for select to authenticated using (private.is_org_member(id));
drop policy if exists organization_members_member_select on public.organization_members;
create policy organization_members_member_select on public.organization_members for select to authenticated using (user_id = (select auth.uid()) or private.is_org_member(organization_id));
drop policy if exists user_profiles_self_insert on public.user_profiles;
create policy user_profiles_self_insert on public.user_profiles for insert to authenticated with check (user_id = (select auth.uid()));
drop policy if exists user_profiles_self_update on public.user_profiles;
create policy user_profiles_self_update on public.user_profiles for update to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
drop policy if exists user_profiles_org_select on public.user_profiles;
create policy user_profiles_org_select on public.user_profiles for select to authenticated using (
  user_id = (select auth.uid()) or exists (
    select 1 from public.organization_members own_member
    join public.organization_members target_member on target_member.organization_id = own_member.organization_id
    where own_member.user_id = (select auth.uid()) and own_member.status = 'active'
      and target_member.user_id = user_profiles.user_id and target_member.status = 'active'
  )
);

-- Preserve role separation: viewers read only; agents cannot administer/delete; only
-- owners/admins can delete; property/unit writes are manager-and-above.
do $policies$
declare
  t text;
  writer_roles text[];
begin
  foreach t in array array['customers','contact_points','conversations','messages','appointments','crm_leads','crm_customer_preferences','crm_activities','crm_tasks','crm_appointments','crm_properties','crm_units','knowledge_chunks'] loop
    if t in ('crm_properties','crm_units') then writer_roles := array['owner','admin','manager'];
    elsif t = 'knowledge_chunks' then writer_roles := array['owner','admin'];
    else writer_roles := array['owner','admin','manager','agent']; end if;

    execute format('alter table public.%I enable row level security',t);
    execute format('drop policy if exists %I on public.%I', 'tenant_select_member', t);
    execute format('drop policy if exists %I on public.%I', 'tenant_insert_writer', t);
    execute format('drop policy if exists %I on public.%I', 'tenant_update_writer', t);
    execute format('drop policy if exists %I on public.%I', 'tenant_delete_admin', t);
    execute format('drop policy if exists %I on public.%I', t || '_organization_access', t);

    execute format('create policy tenant_select_member on public.%I for select to authenticated using (organization_id = nullif(current_setting(''app.current_organization_id'', true), '''')::uuid and private.is_org_member(organization_id))', t);
    execute format('create policy tenant_insert_writer on public.%I for insert to authenticated with check (organization_id = nullif(current_setting(''app.current_organization_id'', true), '''')::uuid and private.has_org_role(organization_id, %L::text[]))', t, writer_roles);
    execute format('create policy tenant_update_writer on public.%I for update to authenticated using (organization_id = nullif(current_setting(''app.current_organization_id'', true), '''')::uuid and private.has_org_role(organization_id, %L::text[])) with check (organization_id = nullif(current_setting(''app.current_organization_id'', true), '''')::uuid and private.has_org_role(organization_id, %L::text[]))', t, writer_roles, writer_roles);
    execute format('create policy tenant_delete_admin on public.%I for delete to authenticated using (organization_id = nullif(current_setting(''app.current_organization_id'', true), '''')::uuid and private.has_org_role(organization_id, ARRAY[''owner'',''admin'']))', t);
    execute format('grant select, insert, update, delete on public.%I to authenticated', t);
  end loop;
end
$policies$;
grant select on public.organizations, public.organization_members, public.user_profiles to authenticated;
