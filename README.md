# Elise AI — Multi-channel Property Receptionist

Elise AI is a local-first implementation of the supplied 7-page Replicant Platform blueprint. It keeps the original property-management CRM dashboard and fictional demo records, then extends the starter with a shared conversation store, a four-role agent workflow, document retrieval, and credential-gated communication/provider adapters.

> **Deployment status (2026-12-04):** ELISE is deployed as a validated demo/staging environment: React portal on Vercel, FastAPI on Render, and PostgreSQL/Auth on Supabase. The latest backend/frontend commit passed CI (23 backend tests and the Vite production build). Live checks verified the public inventory, tenant-scoped inbound enquiry workflow, CRM-backed property answers, and restricted CORS. This is not yet a customer-production rollout: real signup/email delivery, multiple dealer onboarding, provider accounts, durable voice storage, abuse controls and operational monitoring still need owner-side setup. The hosted inventory is fictional demo data. See [Known limitations](#known-limitations) and [VERIFICATION_STATUS.md](VERIFICATION_STATUS.md).

## 1. What's in this build

### Existing CRM preserved

- Dashboard at `/crm` and the original REST endpoints for leads, properties, units, appointments and tasks.
- 10 fictional leads, 4 fictional properties, 9 units, 3 sample tours and 5 follow-up tasks are seeded in development mode.
- Inbound and outbound AI interactions are written into the CRM activity history.
- New inbound contacts are added to the local CRM; AI-confirmed visits are reflected in its appointment list.
- Demo data uses `example.com` email addresses and sample phone numbers. It is not live customer data.

### Shared multi-channel conversation layer

- SMS, email and voice-transcript inputs flow through the same customer identity store and agent workflow.
- A phone number and an email address are **not** automatically merged. Link a verified second contact explicitly through `/api/v1/customers/{customer_id}/contacts`.
- External provider message IDs are deduplicated at insertion time, including concurrent webhook retries.
- Structured customer preferences (bedroom count, budget amount/currency/type, locality and furnishing preference) are stored per customer and reused across channels. The preferences table is created by the app and included in the Supabase schema/migration.
- SQLite enables foreign keys, WAL and a busy timeout. Appointment reservations are unique per resource and start time. A named property/unit is resolved against the demo CRM where possible; cancelled/completed appointments do not reserve the slot.
- `DatabaseEngine` selects local SQLite or PostgreSQL through `DATABASE_URL` without silently switching a requested PostgreSQL backend to SQLite.

### Four agent roles

The shared workflow contains these four blueprint roles:

1. **Orchestrator Router Agent** — normalizes channel context and establishes a shared customer/conversation session key.
2. **Intent Parser & RAG Agent** — classifies the request, extracts an explicit date/time when present and retrieves supporting knowledge chunks.
3. **System Integration & Tool Action Agent** — performs local appointment booking and, when configured, submits the event to the generic calendar REST adapter.
4. **Real-Time Voice Synthesis Agent** — renders voice-channel output through Edge TTS when explicitly enabled.

A response-generation step uses the configured LLM or a deterministic offline fallback. If LangGraph is installed, the roles execute in a compiled `StateGraph`; a sequential fallback keeps the starter testable before dependencies are installed.

### RAG / document knowledge base

- Upload `.txt`, `.md` and text-based `.pdf` documents using `POST /api/v1/knowledge/documents`.
- PDF text is extracted with page labels. Scanned PDFs are not OCR-processed; upload a text-based PDF or OCR it before indexing.
- Chunks and source names are stored in SQLite or PostgreSQL.
- Install `requirements-rag.txt` to enable FastEmbed embeddings (`BAAI/bge-small-en-v1.5`, 384 dimensions). Supabase can store/query those vectors with pgvector; SQLite stores local embedding JSON.
- When embeddings are unavailable, the system uses lexical retrieval instead of pretending semantic search succeeded.
- LLM instructions require company-specific answers to be grounded in retrieved evidence and prohibit claiming an action succeeded unless the action result confirms it.

### Provider adapters

- **Groq:** OpenAI-compatible chat integration through LangChain's `ChatOpenAI`; a `gsk_` key automatically selects `https://api.groq.com/openai/v1`. Default model: `openai/gpt-oss-20b`.
- **Twilio:** outbound SMS adapter and inbound SMS webhook endpoint with `X-Twilio-Signature` validation when an auth token is set.
- **Deepgram:** audio-file transcription endpoint using the configured Nova model (`nova-2` by default).
- **Edge TTS:** optional text-to-speech output for voice transcript requests.
- **Brevo:** optional outbound email adapter.
- **Gmail:** OAuth-based inbox polling for inbound email; OAuth credentials belong only in the local `.env` file.
- **Redis:** optional short-lived last-conversation cache; PostgreSQL remains the source of truth.
- **External property CRM and calendar:** generic authenticated REST adapters are provided as integration boundaries. They are not provider-certified Yardi, RealPage, Entrata, Google Calendar or Microsoft Graph implementations; field mapping, OAuth and webhooks must be implemented for the selected customer's provider.

Outbound message sending is **OFF by default**. Do not enable it until sender identities, consent, test recipients, provider billing and webhook security have been validated.

## 2. Technology stack

| Layer | Implementation |
|---|---|
| API | Python 3.11+, FastAPI, Pydantic v2 |
| Database access | SQLAlchemy 2.x, psycopg 3 |
| Local database | SQLite |
| Hosted database | Supabase PostgreSQL via `DATABASE_URL` / Session Pooler |
| Authentication | Supabase Auth; browser sessions and Supabase-issued JWTs |
| Authorization | Organization membership, role guards and PostgreSQL RLS |
| Agent orchestration | LangGraph, LangChain |
| LLM | Groq GPT-OSS through an OpenAI-compatible endpoint |
| RAG | Chunking, FastEmbed, pgvector or local vector JSON, lexical fallback |
| Voice STT/TTS | Deepgram transcription and Edge TTS synthesis |
| Messaging | Twilio SMS, Brevo email and Gmail inbound polling |
| Cache | Redis (optional) |

## 3. Windows CMD setup

Open CMD in the extracted project folder:

```bat
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Create `.env` from the template **only when one does not already exist**:

```bat
if not exist .env copy .env.example .env
```

If you already have an `.env`, keep it and update only the values you choose. This project does not need your keys pasted into ChatGPT, source files, frontend code or Git.

Optional vector embeddings:

```bat
pip install -r requirements-rag.txt
```

## 4. Configure Groq GPT-OSS

Edit your local `.env`:

```env
LLM_API_KEY=your_groq_api_key
LLM_BASE_URL=
LLM_MODEL=openai/gpt-oss-20b
LLM_TEMPERATURE=0.2
```

The Groq base URL is inferred from a `gsk_` key when `LLM_BASE_URL` is blank. You can explicitly set the documented OpenAI-compatible base URL if needed. Never commit `.env` or put the key in browser JavaScript.

Without an LLM key, the app uses deterministic fallback responses so the CRM and channel workflow can still be demonstrated.

## 5. Run locally

```bat
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open:

- CRM dashboard: `http://127.0.0.1:8000/crm`
- Health: `http://127.0.0.1:8000/health`
- API documentation: `http://127.0.0.1:8000/docs`
- Integration readiness: `http://127.0.0.1:8000/api/v1/integrations/status`

The local database is `data/elise_local.db`. The development CRM demo is seeded when CRM tables are empty. Back up the database before deleting it to reset the demo.

## 6. Supabase PostgreSQL setup and data migration

1. In Supabase, copy the **Session Pooler** connection string for the `postgres` database. Store it in `.env` as `DATABASE_URL`; keep `sslmode=require` and URL-encode special characters in the password.
2. Keep `DATABASE_PATH=data/elise_local.db` as the source SQLite path for the migration script.
3. Run the migration in dry-run mode first:

```bat
python -m scripts.migrate_sqlite_to_supabase
```

4. Review the listed source tables and row counts. Then run the actual migration:

```bat
python -m scripts.migrate_sqlite_to_supabase --apply
```

The script backs up the SQLite file under `data/backups/` before writing, applies the idempotent baseline in `sql/supabase_schema.sql` unless `--skip-schema` is passed, copies supported CRM/conversation tables (including `crm_customer_preferences`) and knowledge chunks while preserving IDs, converts stored 384-value JSON embeddings into pgvector rows when present, and checks destination row counts. It uses `ON CONFLICT DO NOTHING` so a retry does not duplicate rows.

5. Start the app with the same `.env`. A non-empty `DATABASE_URL` selects PostgreSQL; if the connection fails, the app reports the failure rather than silently falling back to SQLite.

The Supabase schema enables `pgcrypto` and `vector` and creates a 384-dimensional `knowledge_chunks` table. If your Supabase project does not permit extension creation for the connected role, enable `vector` from the Supabase Dashboard first and rerun the schema/migration. The `SUPABASE_SERVICE_ROLE_KEY` is not used by the direct SQLAlchemy database connection and is not required for this migration path.

**Backup note:** the migration script writes a local SQLite backup. PostgreSQL backups should be managed through Supabase's backup facilities.

## 7. Supabase Auth and multi-tenant authorization

The React customer portal and dealer workspace use Supabase Auth for signup, login, logout, email confirmation and password recovery. The browser uses only the Supabase URL and publishable key. FastAPI validates Supabase-issued access tokens (JWKS for asymmetric signing keys; Supabase Auth user validation for legacy HS256 projects) and resolves the active organization from `organization_members`. The app does not mint JWTs or require a user-created signing secret.

1. In Supabase Dashboard → Authentication → URL Configuration, set the Site URL to your deployed frontend origin. Add `http://localhost:5173/dealer` and `http://localhost:5173/reset-password` to the allowed redirect URLs for local development.
2. In Supabase Dashboard → Authentication → Providers → Email, enable email/password sign-in and email confirmation according to your launch policy.
3. Set the following in the backend `.env`:

```env
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_PUBLISHABLE_KEY=your_publishable_key
SUPABASE_JWT_AUDIENCE=authenticated
DATABASE_URL=your_supabase_session_pooler_uri
```

4. Set the following in `frontend/.env.local` (publishable key only):

```env
VITE_SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=your_publishable_key
```

5. Apply `migrations/versions/0004_supabase_auth_multi_tenant.sql` in the Supabase SQL Editor after the base CRM schema. It is designed to be re-runnable and preserves the seeded legacy workspace. It provisions the first signup as owner of the unclaimed demo workspace; later signups receive separate organizations. It also keeps role-specific RLS rules: viewers are read-only, agents cannot administer/delete, property/unit changes require manager-or-higher, and knowledge uploads require owner/admin. Do not replace these policies with a generic authenticated `FOR ALL` policy.
6. Run the frontend from `frontend` using `npm install` then `npm run build`; start the backend from the project root with the command in section 5.

Roles are stored in `organization_members`, never trusted from editable user metadata. `organization_id` is the dealer tenant, `auth.users.id` is the staff identity, and customer IDs remain separate. The backend binds the verified user and organization to transaction-local PostgreSQL settings so RLS evaluates both identity and tenant. Public customer enquiry forms do not require a buyer login.

The live Supabase project used during this update already had tenant tables and role-specific RLS policies. The signup-provisioning trigger was applied as an additive migration and verified with a rolled-back test signup; no real user was created and existing customer records were not modified.

## 8. Main environment variables

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Optional PostgreSQL connection string; blank selects SQLite |
| `DATABASE_PATH` | Local SQLite location / migration source |
| `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | Groq or another OpenAI-compatible LLM |
| `REDIS_URL` | Optional Redis cache connection |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER` | Twilio SMS configuration |
| `PUBLIC_BASE_URL` | Public HTTPS origin used when validating Twilio webhooks behind a proxy |
| `DEEPGRAM_API_KEY` | Deepgram transcription |
| `EDGE_TTS_VOICE`, `VOICE_TTS_ENABLED` | Edge TTS voice synthesis; explicitly disabled by default |
| `EMAIL_PROVIDER`, `EMAIL_PROVIDER_API_KEY`, `EMAIL_FROM` | Brevo outbound email |
| `GMAIL_ACCOUNT_EMAIL`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN` | Gmail inbound polling credentials |
| `AUTO_SEND_MESSAGES` | External SMS/email delivery; `false` by default |
| `INBOUND_WEBHOOK_TOKEN` | Optional bearer token for the generic inbound email endpoint |
| `CRM_BASE_URL`, `CRM_API_KEY` | Generic property-CRM event endpoint |
| `CALENDAR_PROVIDER`, `CALENDAR_API_URL`, `CALENDAR_API_KEY` | Generic calendar event endpoint |

## 9. API surface

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Runtime and provider readiness |
| GET | `/crm` | Existing CRM dashboard |
| POST | `/api/v1/channels/sms/inbound` | SMS text test / generic inbound adapter |
| POST | `/api/v1/channels/email/inbound` | Email text test / generic inbound adapter |
| POST | `/api/v1/channels/voice/transcript` | Handle a transcript through the shared agent graph |
| POST | `/api/v1/channels/voice/transcribe` | Transcribe an uploaded audio file via Deepgram |
| GET | `/api/v1/voice/audio/{audio_id}` | Retrieve generated voice response audio |
| POST | `/api/v1/webhooks/twilio/sms` | Twilio inbound SMS webhook |
| POST | `/api/v1/webhooks/email/inbound` | Generic inbound email webhook with optional bearer token |
| POST | `/api/v1/knowledge/documents` | Upload and index a document |
| GET | `/api/v1/knowledge/search?q=...` | Search indexed knowledge chunks |
| POST | `/api/v1/customers/{customer_id}/contacts` | Explicitly link a phone/email to an existing customer |
| GET | `/api/v1/conversations/{conversation_id}/history` | Read shared conversation history |
| GET | `/api/v1/customers/{customer_id}/preferences` | Read persisted structured customer preferences |
| GET/POST/PATCH | `/api/v1/crm/...` | CRM dashboard, lead, property, appointment and task operations |
| GET | `/api/v1/integrations/status` | Provider configuration summary |

## 10. Tests

From the project root:

```bat
python -m pytest -q
```

or use the standard library test runner:

```bat
python -m unittest discover -s tests -p "test_*.py" -v
```

The suite covers CRM seed data, lead/contact synchronization, structured customer preference persistence and extraction, connection cleanup, inbound message deduplication, resource-aware appointment conflicts, legacy appointment schema migration and SQLite backups. Live Supabase/provider integration tests require credentials and are not run in this offline package.

## 11. Security and known limitations

- The API CRM routes require Supabase Auth and organization membership. The legacy HTML `/crm` dashboard is still a local development surface; keep it bound to localhost until it is placed behind the same authentication layer.
- Before production, run real-user signup/email-confirmation/password-reset tests, cross-tenant isolation tests with at least two organizations, invitation acceptance tests, and role-by-role API tests. Add audit trails, rate limits, secret rotation and operational monitoring.
- The SMS webhook is designed to validate Twilio's request signature when `TWILIO_AUTH_TOKEN` is configured. Set `PUBLIC_BASE_URL` to the exact externally visible HTTPS origin/path base when deployed behind a reverse proxy, and configure the same callback URL in Twilio.
- Voice is currently **file-based transcription plus optional TTS**, not a full-duplex SIP/WebRTC/Twilio Media Streams implementation. Barge-in, call transfer, live turn-taking and the blueprint's sub-650 ms voice loop are not implemented or measured.
- Email inbound uses Gmail OAuth polling plus generic JSON adapters. Brevo is used for optional outbound email; provider-specific inbound parsing still requires webhook/provider mapping.
- The property CRM and calendar connectors are generic REST shells. Real Yardi, RealPage, Entrata, Google Calendar and Microsoft Graph adapters need provider-specific APIs, OAuth scopes, schema mappings and test credentials.
- Appointment cancellation/rescheduling, payment collection, native CRM availability lookup and human handoff workflows remain to be implemented.
- Semantic retrieval depends on FastEmbed and, for hosted vector similarity, pgvector. Without those, retrieval uses a lexical fallback.
- No 98% conversational accuracy or 650 ms voice SLA is claimed. These require a defined evaluation set, production telemetry and load testing.

## 12. Blueprint delivery mapping

| Blueprint capability | Current package state |
|---|---|
| Existing property CRM dashboard | Preserved and smoke-tested locally |
| Unified context across voice transcript, SMS and email | Shared store and workflow implemented |
| Four named agent roles | Implemented in a shared LangGraph graph when dependencies are installed |
| Groq GPT-OSS response model | Configurable; key not included |
| Grounded knowledge retrieval | Document ingestion + lexical retrieval; optional FastEmbed/pgvector vectors |
| Supabase PostgreSQL | Schema + SQLite migration script; organization tables, role-specific RLS and Supabase Auth provisioning migration included |
| Supabase Auth + tenant authorization | Signup/login/reset UI, Supabase JWT verification, membership lookup and role guards implemented; live signup awaits real email/provider test |
| Twilio SMS | Inbound webhook + optional outbound sender; needs Twilio account configuration |
| Deepgram and Edge TTS | File STT + optional TTS adapters; Deepgram needs an API key |
| Email | Gmail OAuth polling + optional Brevo outbound; inbox OAuth setup is required |
| Redis | Optional last-conversation cache |
| External CRM/calendar | Generic REST extension points; specific provider integration remains |
| Real-time voice SLA, 98% accuracy and production security | Not yet implemented or validated |

## 13. React customer portal and dealer workspace

The `frontend/` folder contains the ELISE-branded customer landing page and a property-dealer CRM workspace.

Start the backend in one terminal:

```bat
.venv\Scripts\activate
uvicorn app.main:app --reload
```

Start the React frontend in a second terminal:

```bat
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` for the customer portal or `http://127.0.0.1:5173/dealer` for the dealer workspace. See `frontend/README.md` for the channel flow and setup details.

The current UI is configured for the `elise-demo` workspace and does not include a full workspace switcher or invitation-management screen. The backend enforces Supabase JWT membership checks and organization-scoped PostgreSQL RLS, and the public enquiry path resolves an active organization server-side. A two-real-organization end-to-end test is still required before onboarding multiple live dealers.


## Supabase Auth and multi-tenant access
See [AUTH_SETUP.md](AUTH_SETUP.md) for the deployed Supabase signup/login flow, FastAPI JWT verification, organization membership, RLS and the one remaining Auth URL configuration check. The six project migrations listed in [VERIFICATION_STATUS.md](VERIFICATION_STATUS.md) are already applied to the connected Supabase project; do not blindly reapply them.
