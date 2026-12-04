# ELISE AI — implementation status

## Implemented and deployed

- React/Vite customer portal and dealer login/workspace routes on Vercel.
- FastAPI backend on Render, connected to Supabase PostgreSQL and Supabase Auth.
- Supabase JWT verification, organization membership checks, role guards, first-user Owner provisioning, tenant-owned records and PostgreSQL RLS.
- Tenant-scoped public enquiry handling: active organization resolved server-side from the public slug; browser-supplied customer/conversation IDs discarded; public ingress policies operate under the restricted database role without disabling RLS.
- Shared customer/conversation history for inbound channel events.
- LangGraph workflow with four named agent roles; typed state carries the resolved property/unit resource through the compiled graph.
- CRM inventory passed as tenant-scoped structured evidence to the LLM. Property answers use stored unit prices/status; the prompt prohibits inventing amenities, views or availability guarantees.
- Negative booking language such as “do not book” is handled as a property question rather than a scheduling request.
- CORS allowlist constrained to the canonical ELISE frontend and this Vercel project's deployment aliases.
- Supabase migrations for multi-tenant ownership, auth provisioning, public ingress RLS and tenant foreign-key indexes.
- GitHub Actions CI for backend tests and frontend production build.

## Verified against connected services on 2026-12-04

- Render latest deploy and Vercel latest production deployment both use commit `e8e39d75bb9d6be5b5812fd35fe1c85112f4fef7`.
- CI succeeded: 23 backend tests passed; Vite production build passed.
- Live health, Supabase Postgres, public demo inventory, auth SPA routes and CORS policy returned expected results.
- Synthetic enquiry and follow-up used the same customer/conversation; property rent came from the CRM; no booking or outbound message was sent.
- Test customer cleaned up; no critical Supabase advisor findings.

See [VERIFICATION_STATUS.md](VERIFICATION_STATUS.md) for deployment IDs, migration versions, test evidence and remaining setup.

## Not activated or not yet verified

- Real-user signup, email confirmation, sign-in, password reset and two-organization/role isolation test. Email sign-up is enabled and confirmation is required, but the Auth Site URL/redirect allowlist still needs dashboard verification.
- Supabase Auth SMTP / verified sender domain.
- Twilio SMS credentials, Deepgram transcription, Brevo outbound email, Gmail inbound OAuth and secured inbound email credentials.
- Redis cache, vector embeddings/pgvector retrieval, durable audio object storage and the selected external calendar integration.
- Explicit provider-account-to-tenant mapping for multi-dealer inbound provider webhooks.
- Public enquiry rate limiting/CAPTCHA, production monitoring, audit review and load/security testing.

Outbound delivery is deliberately disabled with `AUTO_SEND_MESSAGES=false`. The seeded inventory and customer records are fictional demo data.
