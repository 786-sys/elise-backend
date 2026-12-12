from __future__ import annotations

import re
import uuid
import asyncio
import logging
import time
from collections import defaultdict, deque
from contextlib import contextmanager

from app.integrations.gmail_receiver import GmailInboxPoller
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
import hmac
from html import unescape

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response

from app.agents.workflow import EliseWorkflow
from app.channels.handlers import ChannelHandlers
from app.config import get_settings
from app.auth import require_authenticated_user, require_org_member, require_roles
from app.crm_schemas import LeadCreate, LeadUpdate, TaskCreate
from app.integrations.providers import DeepgramSTT, GenericCalendarAdapter, TwilioProvider
from app.schemas import ContactLinkRequest, InboundMessage, InboundResponse
from app.services.crm import CRMService
from app.services.db import DatabaseEngine, database_auth_context, database_org_context
from app.services.knowledge_base import LocalKnowledgeBase
from app.services.store import ConversationStore

settings = get_settings()
logger = logging.getLogger("elise.api")
database_engine = DatabaseEngine(database_url=settings.database_url, database_path=settings.database_file)
store = ConversationStore(database_engine=database_engine)
# Demo records are local-only and explicitly opt-in. Never seed a hosted Supabase DB.
crm = CRMService(
    seed_demo_data=(settings.app_env == "development" and settings.seed_demo_data and database_engine.dialect == "sqlite"),
    database_engine=database_engine,
)
knowledge_base = LocalKnowledgeBase(Path("data/knowledge_base"), database_engine=database_engine, embedding_model=settings.embedding_model)
workflow = EliseWorkflow(store, knowledge_base, crm)
handlers = ChannelHandlers(store, workflow, crm)
twilio_provider = TwilioProvider()
deepgram_provider = DeepgramSTT()
calendar_adapter = GenericCalendarAdapter()

# Lightweight per-process throttling for public customer-facing ingress. For a
# multi-instance production deployment, also enforce limits at the edge/proxy.
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


def enforce_rate_limit(request: Request, bucket: str, limit: int, window_seconds: int = 60) -> None:
    client_host = request.client.host if request.client else "unknown"
    key = f"{bucket}:{client_host}"
    now = time.monotonic()
    entries = _rate_buckets[key]
    while entries and now - entries[0] > window_seconds:
        entries.popleft()
    if len(entries) >= limit:
        raise HTTPException(status_code=429, detail="Too many requests. Please try again shortly.")
    entries.append(now)


def resolve_channel_tenant(provider: str, channel: str, endpoint: str) -> dict:
    """Resolve a provider destination to one active tenant; never use a demo fallback."""
    if database_engine.dialect != "postgresql":
        raise HTTPException(status_code=503, detail="Provider webhooks require the Supabase PostgreSQL database")
    normalized = (endpoint or "").strip().lower()
    if not normalized:
        raise HTTPException(status_code=422, detail="The provider did not identify the receiving destination")
    try:
        with database_engine.connect() as conn:
            row = conn.execute(
                "SELECT o.id AS organization_id, o.owner_user_id, o.status "
                "FROM public.organization_channel_endpoints e "
                "JOIN public.organizations o ON o.id = e.organization_id "
                "WHERE e.provider = ? AND e.channel = ? AND lower(btrim(e.endpoint)) = ? "
                "AND e.active = TRUE AND o.status = 'active' LIMIT 1",
                (provider, channel, normalized),
            ).fetchone()
    except Exception as exc:
        logger.exception("Could not resolve provider tenant; check migration 0005")
        raise HTTPException(status_code=503, detail="Provider routing is not ready. Apply migration 0005 and configure the receiving destination.") from exc
    if not row or not row.get("owner_user_id"):
        raise HTTPException(status_code=404, detail="No active organization is configured for this receiving destination")
    return {"organization_id": str(row["organization_id"]), "owner_user_id": str(row["owner_user_id"])}


@contextmanager
def tenant_database_scope(tenant: dict):
    org_token = database_org_context.set(tenant["organization_id"])
    auth_token = database_auth_context.set({"sub": tenant["owner_user_id"], "role": "authenticated"})
    try:
        yield
    finally:
        database_auth_context.reset(auth_token)
        database_org_context.reset(org_token)


def gmail_tenant_scope(account_email: str):
    tenant = resolve_channel_tenant("gmail", "email", account_email)
    return tenant_database_scope(tenant)


def validate_production_configuration() -> None:
    """Fail closed when a production process is missing required security settings."""
    if settings.app_env != "production":
        return

    problems: list[str] = []
    if database_engine.dialect != "postgresql":
        problems.append("DATABASE_URL must connect to the Supabase PostgreSQL database")
    if not settings.supabase_url or not settings.supabase_publishable_key:
        problems.append("SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY are required for Supabase Auth")
    if not settings.allowed_origins:
        problems.append("CORS_ORIGINS must contain the deployed frontend origin")
    for origin in settings.allowed_origins:
        parsed = urlsplit(origin)
        if (
            parsed.scheme != "https"
            or not parsed.netloc
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or origin == "*"
        ):
            problems.append("CORS_ORIGINS must contain explicit HTTPS origins without paths, queries or credentials")
            break
    if twilio_provider.configured and not settings.production_base_url_valid:
        problems.append("PUBLIC_BASE_URL must be the public HTTPS backend origin when Twilio is configured")
    if settings.inbound_email_provider.lower() == "brevo" and len(settings.inbound_webhook_token or "") < 32:
        problems.append("INBOUND_WEBHOOK_TOKEN must contain at least 32 characters when Brevo inbound is enabled")
    if problems:
        raise RuntimeError("Invalid production configuration: " + "; ".join(problems))


def validate_production_database_schema() -> None:
    """Detect missing tenant/delivery migrations before accepting production traffic."""
    if settings.app_env != "production":
        return
    try:
        with database_engine.connect() as conn:
            state = conn.execute(
                "SELECT "
                "to_regclass('public.organizations') IS NOT NULL AS organizations_ready, "
                "to_regclass('public.organization_members') IS NOT NULL AS memberships_ready, "
                "to_regclass('public.organization_channel_endpoints') IS NOT NULL AS channel_routes_ready, "
                "EXISTS (SELECT 1 FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'messages' "
                "AND column_name = 'delivery_status') AS delivery_tracking_ready"
            ).fetchone()
    except Exception as exc:
        raise RuntimeError("Could not verify the Supabase schema. Check DATABASE_URL and migrations 0004/0005.") from exc

    missing = [
        name for name, ready in (
            ("organizations (migration 0004)", state.get("organizations_ready")),
            ("organization_members (migration 0004)", state.get("memberships_ready")),
            ("organization_channel_endpoints (migration 0005)", state.get("channel_routes_ready")),
            ("messages.delivery_status (migration 0005)", state.get("delivery_tracking_ready")),
        ) if not ready
    ]
    if missing:
        raise RuntimeError("Required Supabase schema is missing: " + ", ".join(missing))


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_production_configuration()
    validate_production_database_schema()
    gmail_poller = None
    gmail_task = None

    if (
        settings.inbound_email_provider.lower() == "gmail"
        and settings.gmail_inbound_configured
    ):
        gmail_poller = GmailInboxPoller(settings, handlers, tenant_scope_factory=gmail_tenant_scope)

        gmail_task = asyncio.create_task(
            gmail_poller.run_forever(),
            name="elise-gmail-inbox-poller",
        )

        app.state.gmail_poller = gmail_poller

    else:
        logging.getLogger("uvicorn.error").warning(
            "Gmail poller not started: provider or credentials not configured."
        )

    try:
        yield

    finally:
        if gmail_poller is not None:
            gmail_poller.stop()

        if gmail_task is not None:
            try:
                await asyncio.wait_for(gmail_task, timeout=10)
            except asyncio.TimeoutError:
                gmail_task.cancel()

                try:
                    await gmail_task
                except asyncio.CancelledError:
                    pass

        await handlers.cache.close()
        database_engine.dispose()


app = FastAPI(
    title="Elise AI Replicant Platform",
    version="1.0.0",
    description="Shared multi-channel receptionist with four-agent orchestration, CRM demo, RAG and provider adapters.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Twilio-Signature", "X-Organization-ID"],
)


@app.get("/")
async def root():
    return {
        "project": "Elise AI Replicant Platform",
        "status": "running",
        "milestone": "multi-channel agent foundation",
        "crm": "/crm",
        "docs": "/docs",
    }


@app.get("/api/v1/organizations")
async def list_my_organizations(claims: dict = Depends(require_authenticated_user)):
    """Return only workspaces for which the signed-in Supabase user is an active member."""
    auth_token = database_auth_context.set({"sub": claims["sub"], "role": "authenticated"})
    try:
        with database_engine.connect() as conn:
            rows = conn.execute(
                "SELECT o.id, o.name, o.slug, o.status, om.role "
                "FROM public.organization_members om "
                "JOIN public.organizations o ON o.id = om.organization_id "
                "WHERE om.user_id = ? AND om.status = 'active' AND o.status = 'active' "
                "ORDER BY o.created_at",
                (claims["sub"],),
            ).fetchall()
        return {"items": rows}
    finally:
        database_auth_context.reset(auth_token)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "database": database_engine.backend_name,
        "langgraph": workflow.graph.__class__.__name__ if workflow.graph else "unavailable",
        "llm_configured": bool(settings.llm_api_key),
        "redis_configured": bool(settings.redis_url),
        "twilio_configured": twilio_provider.configured,
        "deepgram_configured": bool(settings.deepgram_api_key),
        "edge_tts_configured": bool(settings.edge_tts_voice),
        "email_configured": handlers.email.configured,
        "vector_embeddings_available": bool(getattr(knowledge_base, "embedding_available", False)),
    }


@app.get("/crm", response_class=HTMLResponse)
async def crm_dashboard():
    html_path = Path(__file__).parent / "templates" / "crm_dashboard.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


# Shared AI channel handlers: all three channels use the same graph and customer history.


async def _handle_public_channel(channel: str, payload: InboundMessage):
    """Bind a public portal enquiry to the exact active organization selected by its slug."""
    slug = (payload.organization_slug or "").strip().lower()
    if not slug:
        raise HTTPException(status_code=422, detail="organization_slug is required for public enquiries")

    # SQLite remains a single-tenant local demo only. Keep its one explicit demo
    # slug working without creating a fake multi-tenant/RLS model in SQLite.
    if database_engine.dialect != "postgresql":
        if settings.app_env == "development" and slug == "elise-demo":
            return await handlers.handle(channel, payload)
        raise HTTPException(503, detail="Public organization routing requires Supabase PostgreSQL")

    try:
        with database_engine.connect() as conn:
            organization = conn.execute(
                "SELECT id, owner_user_id, status FROM public.organizations WHERE slug = ? LIMIT 1",
                (slug,),
            ).fetchone()
    except Exception as exc:
        logger.exception("Could not resolve public portal organization")
        raise HTTPException(status_code=503, detail="Public portal is not ready. Check the Supabase schema and organization setup.") from exc
    if not organization or organization.get("status") != "active" or not organization.get("owner_user_id"):
        raise HTTPException(status_code=404, detail="Active organization workspace not found")
    tenant = {
        "organization_id": str(organization["id"]),
        "owner_user_id": str(organization["owner_user_id"]),
    }
    with tenant_database_scope(tenant):
        return await handlers.handle(channel, payload)


@app.post("/api/v1/channels/sms/inbound", response_model=InboundResponse)
async def sms_inbound(request: Request, payload: InboundMessage):
    enforce_rate_limit(request, f"public-sms:{payload.organization_slug or 'missing'}", 20)
    try:
        return await _handle_public_channel("sms", payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/channels/email/inbound", response_model=InboundResponse)
async def email_inbound(request: Request, payload: InboundMessage):
    enforce_rate_limit(request, f"public-email:{payload.organization_slug or 'missing'}", 20)
    try:
        return await _handle_public_channel("email", payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/channels/voice/transcript", response_model=InboundResponse)
async def voice_transcript(request: Request, payload: InboundMessage):
    enforce_rate_limit(request, f"public-voice-transcript:{payload.organization_slug or 'missing'}", 10)
    try:
        return await _handle_public_channel("voice", payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/channels/voice/transcribe")
async def voice_transcribe(request: Request, file: UploadFile = File(...)):
    enforce_rate_limit(request, "voice-transcription", 10)
    allowed = {"audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp3", "audio/mp4", "audio/webm", "audio/ogg", "application/octet-stream"}
    if file.content_type and file.content_type not in allowed:
        raise HTTPException(status_code=415, detail="Unsupported audio content type")
    content = await file.read()
    if not content or len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Audio must be non-empty and no larger than 25 MB")
    try:
        return await deepgram_provider.transcribe(content, file.content_type or "application/octet-stream")
    except Exception as exc:
        logger.exception("Deepgram transcription request failed")
        raise HTTPException(status_code=502, detail="Speech transcription failed. Check the Deepgram configuration and server logs.") from exc


@app.get("/api/v1/voice/audio/{audio_id}")
async def voice_audio(audio_id: str):
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", audio_id):
        raise HTTPException(status_code=400, detail="Invalid audio identifier")

    path = Path("data/audio") / f"{audio_id}.mp3"

    if not path.is_file():
        raise HTTPException(status_code=404, detail="Audio response not found")

    return FileResponse(
        path,
        media_type="audio/mpeg",
        filename=f"elise-{audio_id}.mp3",
    )


@app.post("/api/v1/customers/{customer_id}/contacts")
async def link_customer_contact(customer_id: str, payload: ContactLinkRequest, _member: dict = Depends(require_org_member)):
    try:
        store.link_contact(customer_id, payload.contact_type, payload.value)
        return {"status": "linked", "customer_id": customer_id, "contact_type": payload.contact_type}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/customers/{customer_id}/preferences")
async def customer_preferences(customer_id: str, _member: dict = Depends(require_org_member)):
    with store.connect() as conn:
        customer = conn.execute(
            "SELECT id FROM customers WHERE id = ?",
            (customer_id,),
        ).fetchone()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    return {
        "customer_id": customer_id,
        "preferences": crm.get_customer_preferences(customer_id),
    }


@app.get("/api/v1/crm/conversations")
async def crm_conversations(limit: int = Query(100, ge=1, le=250), _member: dict = Depends(require_org_member)):
    """Return recent conversations for the dealer CRM inbox."""
    with store.connect() as conn:
        rows = conn.execute(
            """
            SELECT
                c.id AS conversation_id,
                c.customer_id,
                cu.display_name,
                c.status,
                c.updated_at,
                latest.channel AS last_channel,
                latest.body AS last_message,
                latest.direction AS last_direction,
                l.stage AS lead_stage
            FROM conversations c
            JOIN customers cu ON cu.id = c.customer_id
            LEFT JOIN crm_leads l ON l.customer_id = c.customer_id
            LEFT JOIN messages latest ON latest.id = (
                SELECT m.id
                FROM messages m
                WHERE m.conversation_id = c.id
                ORDER BY m.created_at DESC
                LIMIT 1
            )
            ORDER BY c.updated_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return {"items": rows}


@app.get("/api/v1/conversations/{conversation_id}/history")
async def conversation_history(conversation_id: str, _member: dict = Depends(require_org_member)):
    return {"conversation_id": conversation_id, "messages": store.get_history(conversation_id, limit=100)}


# Knowledge base ingestion/search. Uploaded PDFs are text-extracted; OCR is not silently applied.
@app.post("/api/v1/knowledge/documents")
async def upload_knowledge_document(file: UploadFile = File(...), _member: dict = Depends(require_roles("owner", "admin", "manager"))):
    filename = Path(file.filename or "document.txt").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".txt", ".md", ".pdf"}:
        raise HTTPException(status_code=415, detail="Upload a .txt, .md or text-based .pdf file")
    raw = await file.read()
    if not raw or len(raw) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Document must be non-empty and no larger than 15 MB")
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
            import io
            reader = PdfReader(io.BytesIO(raw))
            text = "\n\n".join(f"[Page {index + 1}]\n{page.extract_text() or ''}" for index, page in enumerate(reader.pages))
        except ImportError as exc:
            raise HTTPException(status_code=503, detail="Install pypdf to ingest PDF documents") from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Could not read PDF text: {exc}") from exc
    else:
        text = raw.decode("utf-8", errors="replace")
    if not text.strip():
        raise HTTPException(status_code=422, detail="No extractable text found; scanned PDFs need OCR before upload")
    source = f"{uuid.uuid4().hex}_{filename.replace(' ', '_')}"
    target = Path("data/knowledge_base") / source
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    result = knowledge_base.index_document(source, text)
    return {"status": "indexed", **result, "vector_search": result.get("embedded", False)}


@app.get("/api/v1/knowledge/search")
async def knowledge_search(q: str = Query(..., min_length=2, max_length=1000), top_k: int = Query(5, ge=1, le=20), _member: dict = Depends(require_org_member)):
    return {"query": q, "results": knowledge_base.retrieve(q, top_k=top_k)}


# Twilio webhook. Reject unsigned requests and resolve the called number to one tenant.
@app.post("/api/v1/webhooks/twilio/sms")
async def twilio_sms_webhook(request: Request):
    if not twilio_provider.configured or not settings.twilio_auth_token:
        raise HTTPException(status_code=503, detail="Twilio webhook is not configured on the server")
    if settings.app_env == "production" and not settings.production_base_url_valid:
        raise HTTPException(status_code=503, detail="Set PUBLIC_BASE_URL to the public HTTPS backend origin before enabling Twilio webhooks")

    form = await request.form()
    data = {key: str(value) for key, value in form.items()}
    signature = request.headers.get("X-Twilio-Signature")
    if settings.public_base_url:
        webhook_url = settings.public_base_url.rstrip("/") + request.url.path
        if request.url.query:
            webhook_url += "?" + request.url.query
    else:
        webhook_url = str(request.url)
    if not twilio_provider.validate_webhook(webhook_url, data, signature):
        raise HTTPException(status_code=403, detail="Invalid Twilio webhook signature")

    sender = data.get("From", "").strip()
    recipient = data.get("To", "").strip()
    body = data.get("Body", "").strip()
    if not sender or not recipient or not body:
        raise HTTPException(status_code=422, detail="Twilio webhook is missing From, To or Body")

    tenant = resolve_channel_tenant("twilio", "sms", recipient)
    payload = InboundMessage(sender=sender, text=body, external_message_id=data.get("MessageSid"))
    with tenant_database_scope(tenant):
        result = await handlers.handle("sms", payload)
    delivery = result.get("delivery")
    if isinstance(delivery, dict) and delivery.get("status") == "failed":
        # A 5xx response allows a configured Twilio webhook retry policy to retry this event.
        raise HTTPException(status_code=503, detail="ELISE could not deliver the SMS reply; retry is required")
    return Response(content="<?xml version=\"1.0\" encoding=\"UTF-8\"?><Response></Response>", media_type="application/xml")


@app.post("/api/v1/webhooks/email/inbound", response_model=InboundResponse)
async def email_webhook(request: Request, payload: InboundMessage):
    token = settings.inbound_webhook_token or ""
    authorization = request.headers.get("Authorization", "")
    if len(token) < 32 or not hmac.compare_digest(authorization, f"Bearer {token}"):
        raise HTTPException(status_code=403, detail="Invalid or unconfigured inbound webhook token")
    return await _handle_public_channel("email", payload)


async def _process_brevo_inbound(request: Request, supplied_token: str):
    token = settings.inbound_webhook_token or ""
    if len(token) < 32 or not hmac.compare_digest(supplied_token, token):
        raise HTTPException(status_code=403, detail="Invalid or unconfigured Brevo webhook token")

    try:
        data = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc

    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise HTTPException(status_code=422, detail="Brevo payload must contain a non-empty items array")

    results = []
    skipped = 0
    for item in items:
        if not isinstance(item, dict):
            skipped += 1
            continue
        sender_data = item.get("From") or {}
        sender = sender_data.get("Address") if isinstance(sender_data, dict) else None
        recipients = []
        for mailbox in item.get("To") or []:
            if isinstance(mailbox, dict) and mailbox.get("Address"):
                recipients.append(mailbox["Address"])
        for recipient in item.get("Recipients") or []:
            if isinstance(recipient, str):
                recipients.append(recipient)
        message_text = item.get("ExtractedMarkdownMessage") or item.get("RawTextBody") or ""
        if not message_text and item.get("RawHtmlBody"):
            message_text = unescape(re.sub(r"<[^>]+>", " ", item["RawHtmlBody"]))
        if not sender or not message_text.strip() or not recipients:
            skipped += 1
            continue

        tenant = None
        for recipient in recipients:
            try:
                tenant = resolve_channel_tenant("brevo", "email", recipient)
                break
            except HTTPException as exc:
                if exc.status_code not in {404, 422}:
                    raise
        if tenant is None:
            skipped += 1
            continue

        inbound_message = InboundMessage(
            sender=sender,
            display_name=sender_data.get("Name"),
            subject=item.get("Subject"),
            text=message_text.strip()[:12000],
            external_message_id=item.get("MessageId"),
        )
        with tenant_database_scope(tenant):
            result = await handlers.handle("email", inbound_message)
        delivery = result.get("delivery")
        if isinstance(delivery, dict) and delivery.get("status") == "failed":
            raise HTTPException(status_code=503, detail="ELISE could not deliver the email reply; retry is required")
        results.append({
            "message_id": item.get("MessageId"),
            "customer_id": result["customer_id"],
            "conversation_id": result["conversation_id"],
            "intent": result["intent"],
            "delivery": delivery,
        })

    if not results:
        raise HTTPException(status_code=422, detail="No valid inbound emails matched a configured organization")
    return {"status": "processed", "processed": len(results), "skipped": skipped, "results": results}


@app.post("/api/v1/webhooks/brevo/inbound/{webhook_token}")
async def brevo_inbound_webhook(request: Request, webhook_token: str):
    return await _process_brevo_inbound(request, webhook_token)


@app.post("/api/v1/webhooks/brevo/inbound")
async def brevo_inbound_webhook_legacy(request: Request):
    # Kept for installations that explicitly configure an Authorization header.
    authorization = request.headers.get("Authorization", "")
    prefix = "Bearer "
    if not authorization.startswith(prefix):
        raise HTTPException(status_code=403, detail="Configure the Brevo webhook URL with its secret path token")
    return await _process_brevo_inbound(request, authorization[len(prefix):])

# CRM dashboard and APIs.
@app.get("/api/v1/crm/dashboard")
async def crm_dashboard_data(_member: dict = Depends(require_org_member)):
    return crm.dashboard()


@app.get("/api/v1/crm/leads")
async def crm_leads(search: str | None = None, stage: str | None = None, priority: str | None = None, limit: int = Query(100, ge=1, le=250), _member: dict = Depends(require_org_member)):
    return {"items": crm.list_leads(search=search, stage=stage, priority=priority, limit=limit)}


@app.get("/api/v1/crm/leads/{customer_id}")
async def crm_lead_detail(customer_id: str, _member: dict = Depends(require_org_member)):
    result = crm.get_lead(customer_id)
    if not result:
        raise HTTPException(status_code=404, detail="CRM lead not found")
    return result



@app.post("/api/v1/crm/leads")
async def crm_create_lead(
    payload: LeadCreate,
    response: Response,
    _member: dict = Depends(require_roles("owner", "admin", "manager", "agent")),
):
    try:
        customer_id = store.resolve_customer(
            payload.email or payload.phone,
            "email" if payload.email else "sms",
            display_name=payload.full_name
        )

        if payload.phone and payload.email:
            store.link_contact(
                customer_id,
                "phone",
                payload.phone
            )

        # Return the existing lead instead of inserting a duplicate.
        existing = crm.get_lead(customer_id)

        if existing:
            response.status_code = 200

            updates = {}

            if payload.email and not existing.get("email"):
                updates["email"] = payload.email

            if payload.phone and not existing.get("phone"):
                updates["phone"] = payload.phone

            if payload.full_name and not existing.get("full_name"):
                updates["full_name"] = payload.full_name

            if updates:
                return crm.update_lead(customer_id, updates)

            return existing

        response.status_code = 201

        return crm.create_lead(
            customer_id,
            payload.model_dump()
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc)
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not create lead: {exc}"
        ) from exc



@app.patch("/api/v1/crm/leads/{customer_id}")
async def crm_update_lead(customer_id: str, payload: LeadUpdate, _member: dict = Depends(require_roles("owner", "admin", "manager", "agent"))):
    try:
        result = crm.update_lead(customer_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="CRM lead not found")
    return result


@app.get("/api/v1/public/properties")
async def public_properties(organization_slug: str = Query("elise-demo", min_length=2, max_length=120)):
    """Public listing data for the selected dealer landing page; only available units are exposed."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,118}[a-z0-9]", organization_slug.lower()):
        raise HTTPException(status_code=422, detail="Invalid organization slug")
    if database_engine.dialect != "postgresql":
        if settings.app_env == "development" and organization_slug.lower() == "elise-demo":
            items = []
            for property_item in crm.list_properties():
                available_units = [
                    unit for unit in property_item.get("units", [])
                    if unit.get("availability") == "available"
                ]
                if available_units:
                    items.append({
                        **property_item,
                        "units": available_units,
                        "available_units": len(available_units),
                    })
            return {"items": items}
        raise HTTPException(503, detail="Public listing routing requires Supabase PostgreSQL")
    with database_engine.connect() as conn:
        org = conn.execute("SELECT id FROM public.organizations WHERE slug = ?", (organization_slug,)).fetchone()
        if not org:
            raise HTTPException(status_code=404, detail="Organization workspace not found")
        properties = conn.execute(
            "SELECT id,name,locality,address,property_type,total_units,description,created_at "
            "FROM public.crm_properties WHERE organization_id = ? ORDER BY locality,name",
            (org["id"],),
        ).fetchall()
        items = []
        for prop in properties:
            units = conn.execute(
                "SELECT id,property_id,unit_code,bedrooms,bathrooms,area_sqft,monthly_rent,availability,floor_number "
                "FROM public.crm_units WHERE organization_id = ? AND property_id = ? AND availability = 'available' ORDER BY unit_code",
                (org["id"], prop["id"]),
            ).fetchall()
            item = dict(prop)
            item["units"] = [dict(unit) for unit in units]
            item["available_units"] = len(units)
            items.append(item)
    return {"items": items}

@app.get("/api/v1/crm/properties")
async def crm_properties(_member: dict = Depends(require_org_member)):
    return {"items": crm.list_properties()}


@app.get("/api/v1/crm/appointments")
async def crm_appointments(status: str | None = None, _member: dict = Depends(require_org_member)):
    return {"items": crm.list_appointments(status=status)}


@app.get("/api/v1/crm/tasks")
async def crm_tasks(status: str | None = None, _member: dict = Depends(require_org_member)):
    return {"items": crm.list_tasks(status=status)}


@app.post("/api/v1/crm/tasks", status_code=201)
async def crm_create_task(payload: TaskCreate, _member: dict = Depends(require_roles("owner", "admin", "manager", "agent"))):
    if payload.customer_id and not crm.get_lead(payload.customer_id):
        raise HTTPException(status_code=404, detail="CRM lead not found")
    return crm.create_task(payload.customer_id, payload.title, payload.due_at, payload.priority, payload.assigned_to)


@app.get("/api/v1/integrations/status")
async def integrations_status(_member: dict = Depends(require_org_member)):
    return {
        "calendar": {"configured": calendar_adapter.configured, "provider": settings.calendar_provider or "local"},
        "property_crm": {"configured": bool(settings.crm_base_url and settings.crm_api_key)},
        "redis": {"configured": bool(settings.redis_url)},
        "email": {"provider": settings.email_provider, "configured": handlers.email.configured},
        "outbound_delivery_enabled": settings.auto_send_messages,
    }
