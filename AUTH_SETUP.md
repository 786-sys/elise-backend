# Supabase Auth and multi-tenant setup

## What the application now enforces

- Supabase Auth sessions are verified by FastAPI. Asymmetric JWTs use the project's JWKS; legacy HS256 sessions are validated against Supabase Auth.
- Every dealer API request resolves the signed-in user against `organization_members` and requires an active organization membership.
- The frontend's workspace selector sends the selected ID in `X-Organization-ID`. A user with multiple memberships must select a workspace; the backend no longer silently chooses the first one.
- PostgreSQL connections receive transaction-local user and organization context so the role-aware RLS policies from migration 0004 apply.
- Public portal requests require an explicit organization slug. Provider webhooks resolve the tenant from their receiving phone number/email address. There is no implicit fallback to the demo organization.
- Local SQLite is for development/demo only. Multi-tenant production requires Supabase PostgreSQL and RLS.

## Required configuration

Backend `.env`:

```env
APP_ENV=production
DATABASE_URL=your_supabase_postgres_connection_string
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_PUBLISHABLE_KEY=your_publishable_key
SUPABASE_JWT_AUDIENCE=authenticated
CORS_ORIGINS=https://your-frontend-domain.example
PUBLIC_BASE_URL=https://your-backend-domain.example
SEED_DEMO_DATA=false
AUTO_SEND_MESSAGES=false
```

Use the Supabase database connection string appropriate for your hosting provider (Session Pooler is commonly suitable for application connections). Keep database credentials server-side. Never put a database password, service-role key, Twilio secret, Brevo API key, or Gmail refresh token in a `VITE_` variable.

Frontend `frontend/.env.local`:

```env
VITE_API_ROOT=https://your-backend-domain.example
VITE_SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=your_publishable_key
VITE_ORGANIZATION_SLUG=your-workspace-slug
```

## Apply database migrations safely

1. Back up the Supabase project and confirm `SUPABASE_URL` and `DATABASE_URL` refer to the same project.
2. Apply `sql/supabase_schema.sql` if the base schema does not already exist.
3. Apply `migrations/versions/0004_supabase_auth_multi_tenant.sql` in the Supabase SQL Editor. This migration establishes organizations, memberships, owner-on-signup provisioning, and role-aware RLS.
4. Apply `migrations/versions/0005_tenant_delivery_and_channel_routing.sql` after 0004. It changes selected uniqueness constraints to include `organization_id`, removes the implicit legacy-tenant default from new rows, adds message-delivery state, and creates the provider endpoint mapping table.
5. Inspect the SQL Editor output and verify the new table exists before configuring webhooks. Do not apply migrations against production without a current backup. These migrations are included in the project but have **not** been executed against your live database by this repair task.

Migration 0005 intentionally changes uniqueness boundaries. Existing globally unique values remain valid, but review the migration against your actual schema and any local custom constraints before running it.

## Configure receiving destinations

Insert one mapping for each provider destination. Replace the placeholders; do not use the sample values literally.

```sql
-- Twilio: one receiving E.164 number belongs to one organization.
insert into public.organization_channel_endpoints (organization_id, provider, channel, endpoint)
select id, 'twilio', 'sms', '+91XXXXXXXXXX'
from public.organizations
where slug = 'your-workspace-slug';

-- Brevo: map the exact inbound recipient address to an organization.
insert into public.organization_channel_endpoints (organization_id, provider, channel, endpoint)
select id, 'brevo', 'email', 'enquiries@example.com'
from public.organizations
where slug = 'your-workspace-slug';

-- Gmail: the configured mailbox profile address maps to one organization.
insert into public.organization_channel_endpoints (organization_id, provider, channel, endpoint)
select id, 'gmail', 'email', 'inbox@example.com'
from public.organizations
where slug = 'your-workspace-slug';
```

Run each insert only once. The table enforces that one provider+channel+address/number maps to one organization. The current single Gmail poller supports one authenticated Gmail mailbox per backend deployment. The Twilio and Brevo sender credentials/from-address are deployment-level settings in this version; separate per-tenant sender accounts require a further provider-credential management feature.

## Provider security and setup

See [PROVIDER_SETUP_AND_REPAIR_NOTES.md](PROVIDER_SETUP_AND_REPAIR_NOTES.md) for Twilio signature setup, Brevo inbound secret URL, Gmail OAuth scope guidance, delivery behavior, rate-limit caveats, and the validation boundaries of this package.

## Organization roles

- `owner`, `admin`, `manager`, and `agent` can manage leads and tasks according to the API role guards.
- Only `owner`, `admin`, and `manager` can upload knowledge documents.
- `viewer` is read-only.
- Membership and role data are read from the database; authorization does not trust editable `user_metadata`.

An owner can add an already registered user with an explicit role in the Supabase SQL Editor:

```sql
insert into public.organization_members (organization_id, user_id, role, status)
select o.id, u.id, 'agent', 'active'
from public.organizations o
join auth.users u on lower(u.email) = lower('employee@example.com')
where o.slug = 'your-workspace-slug'
on conflict (organization_id, user_id)
do update set role = excluded.role, status = 'active';
```

## Important limitations

- The customer portal is intentionally public and uses `organization_slug`; server-side IP throttling is a basic guard, not a substitute for CDN/WAF rate limiting, CAPTCHA or bot protection. Since public submissions can trigger automated replies after outbound sending is enabled, add abuse controls and customer contact verification before launch.
- Provider webhooks must be configured with the correct receiving destination mapping before use.
- The backend uses one configured Twilio sender number and one Brevo sender identity for this deployment. Do not promise a unique sender identity per organization until per-tenant provider credentials are implemented.
- Public voice upload/transcription is rate-limited but not authenticated because it is part of the public customer portal. Use edge limits and abuse monitoring.
- SQLite does not provide PostgreSQL RLS; do not use it for multi-tenant production.
