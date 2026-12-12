# Elise AI — Multi-channel Property Receptionist

Elise AI is a local-first implementation of the supplied 7-page Replicant Platform blueprint. It keeps the original property-management CRM dashboard and fictional demo records, then extends the starter with a shared conversation store, a four-role agent workflow, document retrieval, and credential-gated communication/provider adapters.

> **Implementation status:** this is an integrated development MVP with Supabase Auth and organization-scoped authorization code. A production deployment still requires real-user end-to-end testing, provider credentials, monitoring and operational security review. The local CRM and SQLite path work without external credentials. Supabase, Groq, Twilio, Deepgram, Edge TTS, Brevo, Gmail polling, Redis and generic external CRM/calendar adapters activate only when configured. See [Known limitations](#known-limitations) before using it with real customers.

## 1. What's in this build

### Existing CRM preserved

- Dashboard at `/crm` and the original REST endpoints for leads, properties, units, appointments and tasks.
- Optional local demo seeding (`SEED_DEMO_DATA=true`) creates 10 fictional leads, 4 fictional properties, 9 units, 3 sample tours and 5 follow-up tasks. It is off by default and never runs against PostgreSQL.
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
- **Twilio:** outbound SMS adapter sends the generated reply body; inbound webhook requests require `X-Twilio-Signature` validation.
- **Deepgram:** audio-file transcription endpoint using the configured Nova model (`nova-2` by default).
- **Edge TTS:** optional text-to-speech output for voice transcript requests.
- **Brevo:** optional outbound email adapter.
- **Gmail:** OAuth-based inbox polling for inbound email; OAuth credentials belong only in the local `.env` file.
- **Redis:** optional short-lived last-conversation cache; PostgreSQL remains the source of truth.
- **External property CRM and calendar:** generic authenticated REST adapters are provided as integration boundaries. They are not provider-certified Yardi, RealPage, Entrata, Google Calendar or Microsoft Graph implementations; field mapping, OAuth and webhooks must be implemented for the selected customer's provider.

Outbound message sending is **OFF by default** (`AUTO_SEND_MESSAGES=false`). The current repair package persists delivery status and can retry a failed saved reply when the provider replays/poller reprocesses the original event; it is not a separate always-on background delivery queue. Do not enable sending until sender identities, consent, test recipients, provider billing and webhook security have been validated.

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

Create `.env` from the template **only when one does not already exist**. For a local CRM demo with sample records, set `SEED_DEMO_DATA=true`; the default is `false`:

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

5. Apply `migrations/versions/0004_supabase_auth_multi_tenant.sql` after the base schema, then apply `migrations/versions/0005_tenant_delivery_and_channel_routing.sql`. Back up the project first and inspect the migration output. Migration 0005 scopes selected uniqueness constraints to organizations, removes the implicit demo-tenant default for new rows, adds delivery tracking, and creates provider destination mappings.
6. Configure `CORS_ORIGINS`, `PUBLIC_BASE_URL`, and the frontend `VITE_API_ROOT`. Insert each Twilio/Brevo/Gmail receiving destination into `organization_channel_endpoints` as described in [AUTH_SETUP.md](AUTH_SETUP.md).
7. Run the frontend from `frontend` using `npm install` then `npm run build`; start the backend from the project root with the command in section 5.

Roles are stored in `organization_members`, never trusted from editable user metadata. `organization_id` is the dealer tenant, `auth.users.id` is the staff identity, and customer IDs remain separate. The backend binds the verified user and organization to transaction-local PostgreSQL settings so RLS evaluates both identity and tenant. Public customer enquiry forms do not require a buyer login.

The uploaded source package includes the migration files, but this repair task did not execute migrations against your live Supabase project or send live provider messages. Run and verify the migrations only after a Supabase backup.

## 8. Main environment variables

| Variable | Purpose |
|---|---|
| `APP_ENV` | Use `development` locally and `production` for deployment; production refuses SQLite and missing Supabase migrations |
| `CORS_ORIGINS` | Comma-separated, explicit HTTPS frontend origins in production |
| `SEED_DEMO_DATA` | Opt-in local SQLite demo seed; defaults to `false` |
| `DATABASE_URL` | Optional PostgreSQL connection string locally; production requires Supabase PostgreSQL |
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
| `INBOUND_WEBHOOK_TOKEN` | Long random secret for generic email/Brevo inbound webhook protection (at least 32 characters for Brevo) |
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

The dealer workspace selector now loads real memberships from the authenticated backend and sends the selected organization ID with API requests. Multi-tenant production still depends on applying migrations 0004 and 0005, configuring each inbound provider destination mapping, and verifying RLS against two or more real test organizations. The customer portal is public by design and needs edge/CDN rate limiting and bot protection before launch.


## Supabase Auth and multi-tenant access
See [AUTH_SETUP.md](AUTH_SETUP.md) for the new Supabase signup/login flow, FastAPI JWT verification, organization membership, RLS migration, and safe setup sequence. Apply migration `0004_supabase_auth_multi_tenant.sql` only after backing up your database.
