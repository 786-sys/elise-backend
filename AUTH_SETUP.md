# Supabase Auth and multi-tenant setup

## Implemented

- React Supabase Auth client with persisted/refreshable sessions.
- Dealer portal login gate, signup, email confirmation redirect, password reset and sign-out.
- FastAPI verification of Supabase JWTs (JWKS for asymmetric signing keys; Supabase Auth `/user` verification for legacy HS256).
- Organization membership lookup and request-scoped PostgreSQL identity. Authenticated CRM requests use the user's Supabase JWT claims and organization role.
- First-user Owner workspace provisioning, tenant foreign keys, role-aware RLS and public-enquiry RLS that keeps the database's RLS enabled.

## Hosted configuration already applied

Backend Render and frontend Vercel are connected to the same Supabase project. The Vercel public environment values point to the deployed API, the Supabase project and the `elise-demo` organization slug. Server-only credentials are kept out of frontend `VITE_*` variables.

The following six migrations have already been applied to the connected project (see [VERIFICATION_STATUS.md](VERIFICATION_STATUS.md) for versions):
- multi-tenant Auth/schema provisioning
- tenant-scoped foreign keys
- invitation insert hardening
- Auth signup organization provisioning
- tenant-scoped public ingress RLS
- tenant foreign-key performance indexes

**Do not reapply old migration 0004 as a setup step.** Back up the database before any future schema changes.

## One required dashboard check: Auth URL Configuration

Open the Supabase project → **Authentication → URL Configuration**:

`https://supabase.com/dashboard/project/kyravuvzkowiqvguyxaf/auth/url-configuration`

Set:

**Site URL**
```
https://elise-ai-frontend.vercel.app
```

**Additional Redirect URLs**
```
https://elise-ai-frontend.vercel.app/**
https://elise-ai-frontend-*-2023tahasayyed-4050s-projects.vercel.app/**
http://localhost:5173/**
```

The application sends email confirmation callbacks to `/dealer` and password reset callbacks to `/reset-password`. The Vercel SPA rewrite serves both routes. The public Supabase Auth settings endpoint confirms email signup is enabled and confirmation is required, but it does not expose the configured Site URL or redirect allowlist; those values must be checked in the dashboard.

## Real signup test (not performed yet)

After verifying the URL configuration and setting a verified SMTP sender for Supabase Auth:

1. Open `https://elise-ai-frontend.vercel.app/login`.
2. Create a test dealer workspace with an address you control.
3. Confirm the email link returns to `/dealer`.
4. Sign in, open the CRM, then test password reset using `/reset-password`.
5. Repeat with a second test account/workspace and verify that neither account can read or modify the other's records.
6. Delete test users/workspaces only after confirming their ownership and dependent records.

Do not paste passwords or secret keys into chat. Keep the Supabase service-role/secret key server-side only.

## Roles

- `owner`, `admin`, `manager`, and `agent` can create/update leads and tasks.
- Only `owner`, `admin`, and `manager` can upload knowledge documents.
- `viewer` is read-only.
- Membership schema supports multiple organizations, but the current API selects the first active membership; a complete workspace switcher and invitation/member management UI are not yet included.

## Provider and public-ingress notes

- Browser-origin CORS is restricted to the canonical ELISE frontend and this Vercel project's deployment aliases.
- Public website enquiries resolve the active organization from `organization_slug`; untrusted customer/conversation IDs are discarded.
- Twilio and Brevo provider webhooks currently route to the configured default demo organization. Implement explicit provider-account-to-tenant mapping before connecting multiple dealers.
- Keep `AUTO_SEND_MESSAGES=false` until verified sender accounts, consent, tenant mapping and webhook callbacks are ready.
- Add public enquiry rate limiting/CAPTCHA and monitoring before advertising the portal to real customers.
