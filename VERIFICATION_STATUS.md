# ELISE AI — live verification status

Last checked: **2026-12-04**

## Deployed services

- Customer portal: https://elise-ai-frontend.vercel.app
- Backend API: https://elise-ai-backend.onrender.com
- Health endpoint: https://elise-ai-backend.onrender.com/health
- GitHub: https://github.com/786-sys/elise-backend
- Supabase project: `kyravuvzkowiqvguyxaf`

Latest source commit: `e8e39d75bb9d6be5b5812fd35fe1c85112f4fef7` (`fix: constrain property answers to verified CRM facts`).

- Render deployment `dep-dc9fe84cpn9c73be0iag`: **live** on the latest commit.
- Vercel deployment `dpl_C6UZBz7uYfaJWfVphqMJ8TNS5pAq`: **READY** on the latest commit.
- GitHub Actions run `47386534809`: **success**. Backend: **23 passed**. Frontend: `npm ci` and `npm run build` passed.

## Supabase database and Auth

Applied project migrations:

1. `20261204115121 supabase_auth_multitenant`
2. `20261204115455 tenant_scoped_foreign_keys`
3. `20261204120421 organization_invitation_insert_hardening`
4. `20261204140931 auth_signup_organization_provisioning`
5. `20261204170652 public_ingress_tenant_rls_and_scoped_uniques`
6. `20261204171958 tenant_fk_performance_indexes`

The `auth.users` trigger `on_auth_user_created_elise` and its owner-workspace provisioning function are present. A rollback-only test exercised the provisioning logic without creating an Auth user. A separate rollback-only test verified that a server-scoped public enquiry can insert tenant-owned records under the restricted `authenticated` role while RLS remains enabled.

The Supabase advisor currently reports **no critical findings**. Performance/info warnings remain (including RLS initialization planning, multiple permissive policies, the pgvector extension schema, and indexes not yet used by query plans); review these as real workload grows. The unindexed tenant foreign-key finding was addressed with the 15 child-side indexes in migration 6.

## Live smoke tests completed

- `GET /health`: HTTP 200; PostgreSQL/Supabase connected, LangGraph compiled, and LLM configured.
- Public listing endpoint: HTTP 200 and four fictional demo properties returned.
- Frontend routes `/`, `/login`, `/dealer`, and `/reset-password`: HTTP 200.
- CORS preflight: the current ELISE Vercel deployment origin is allowed (HTTP 200); an unrelated Vercel origin is rejected (HTTP 400).
- Synthetic inbound messages: HTTP 200; a “do not book” request is classified as a property question, no appointment is created, and a follow-up rent question returns unit pricing from the tenant CRM snapshot. Both messages reused the same customer and conversation. Outbound delivery remained `not_sent_local_demo`.
- The synthetic verification customer was deleted after the test; no appointment was created.

The displayed property/unit data is seeded demo data, not live market inventory or a verified availability feed.

## Remaining owner-side setup before real customer use

1. In Supabase **Authentication → URL Configuration**, set Site URL to `https://elise-ai-frontend.vercel.app` and add the exact redirect allowlist documented in [AUTH_SETUP.md](AUTH_SETUP.md). The public Auth settings endpoint confirms email sign-up is enabled and confirmation is required, but does not expose Site URL/redirect allowlist values. No real sign-up/password-reset email was sent in this verification.
2. Configure a verified transactional email sender/SMTP for Supabase Auth confirmation and password reset.
3. Add Twilio Account SID/Auth Token/phone number for real SMS. Twilio is currently unconfigured; outbound sending remains disabled.
4. Add Brevo `EMAIL_PROVIDER_API_KEY` and `EMAIL_FROM`, plus a secured inbound webhook token or Gmail OAuth for channel email. Channel email is currently unconfigured.
5. Add Deepgram `DEEPGRAM_API_KEY` for voice transcription. Edge TTS is installed/configured, but `VOICE_TTS_ENABLED=false`; generated audio also needs durable object storage before relying on it in production.
6. Redis is optional and currently not configured. Vector embeddings are unavailable, so knowledge retrieval uses the lexical fallback rather than hosted vector search.
7. Configure and test the selected calendar provider/API credentials and tenant mapping. The generic adapter is an integration boundary, not a completed Google/Microsoft calendar integration.
8. Add rate limiting/CAPTCHA for public enquiry intake, real-user two-tenant/role tests, audit/monitoring and a production security review.

`AUTO_SEND_MESSAGES=false` is intentionally retained. Do not enable real outbound messages until provider identities, consent, tenant routing, billing and webhook callbacks have been validated.
