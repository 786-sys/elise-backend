# Supabase Auth and multi-tenant setup

## What this update adds
- React Supabase Auth client with persisted/refreshable sessions.
- Dealer portal login gate, signup, email confirmation redirect, password reset, and sign-out.
- FastAPI verification of Supabase JWTs: asymmetric ES256/RS256/EdDSA tokens use the project JWKS; legacy HS256 tokens are checked against Supabase Auth `/user`. No locally generated JWT signing secret is used.
- Organization membership lookup and request-scoped PostgreSQL identity (`SET LOCAL ROLE authenticated` + JWT claims) so PostgreSQL RLS is evaluated for authenticated CRM requests.
- Migration creates organizations/memberships, creates an owner workspace on signup, backfills existing rows into a legacy workspace, adds organization ownership columns, and enables RLS.

## Required configuration
Backend `.env`: set `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (for legacy HS256 only), `SUPABASE_JWT_AUDIENCE=authenticated`, and your existing `DATABASE_URL`. Keep service-role keys server-only.
Frontend `frontend/.env.local`: set `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, and `VITE_ORGANIZATION_SLUG` to the dealer workspace slug. The public customer portal reads only listing data for that slug; its inbound enquiries are stored in the same organization. The publishable key is designed for browser use; never put a service-role/secret key in a `VITE_` variable.

## Apply safely
1. Back up your Supabase database.
2. Confirm `SUPABASE_URL` and `DATABASE_URL` point to the same project.
3. Apply `migrations/versions/0004_supabase_auth_multi_tenant.sql` in the Supabase SQL Editor. It is additive and preserves existing rows by assigning them to `Legacy Elise Workspace`.
4. In Supabase Authentication settings, enable email confirmations and add your frontend origin plus `/dealer` and `/reset-password` redirect URLs.
5. Install backend requirements in your existing virtual environment with `pip install -r requirements.txt`. In `frontend`, run `npm install` (this refreshes the existing lockfile for the newly pinned Supabase client), then `npm run build`. Use `npm install`, not `npm ci`, for this first update because the original lockfile did not contain the new package.
6. Create the first account using `/login`. Signup creates a new organization and Owner membership. Existing legacy demo data remains in the legacy organization; it is not automatically exposed to a newly created workspace.

## Organization roles
- `owner`, `admin`, `manager`, and `agent` can create/update leads and tasks.
- Only `owner`, `admin`, and `manager` can upload knowledge documents.
- `viewer` is read-only. All authenticated roles can view the CRM data belonging to their organization.
- The membership table supports all five roles. Until an invitation/member-management screen is added, an owner can assign a role to an already registered user in the Supabase SQL Editor, for example:

```sql
insert into public.organization_members (organization_id, user_id, role, status)
select o.id, u.id, 'agent', 'active'
from public.organizations o
join auth.users u on lower(u.email) = lower('employee@example.com')
where o.slug = 'your-workspace-slug'
on conflict (organization_id, user_id)
do update set role = excluded.role, status = 'active';
```

The current API chooses the user's first active organization membership; a workspace switcher for users belonging to multiple organizations is not included yet.

## Important scope note
This migration establishes tenant ownership and PostgreSQL RLS. The FastAPI CRM request context is applied to PostgreSQL connections. Local SQLite mode does not provide PostgreSQL RLS and should be used only for local demo/testing, not multi-tenant production. Public customer-portal enquiries can be routed with `organization_slug`; third-party Twilio/Brevo webhooks without a tenant identifier still fall back to the legacy workspace and should be mapped to a tenant before multi-dealer production. Provider webhook signature verification and rate limiting/CAPTCHA must be enabled before public production use.
