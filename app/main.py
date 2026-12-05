from __future__ import annotations

import os
import re
import uuid
import asyncio
import logging

from app.integrations.gmail_receiver import GmailInboxPoller
from contextlib import asynccontextmanager
from pathlib import Path
import hmac
import hashlib
import secrets
from html import unescape

from fastapi import FastAPI, File, Header, HTTPException, Query, Request, UploadFile, Depends

from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from app.agents.workflow import EliseWorkflow
from app.channels.handlers import ChannelHandlers
from app.config import get_settings
from app.auth import require_org_member, require_roles
from app.crm_schemas import LeadCreate, LeadUpdate, PropertyCreate, TaskCreate, UnitCreate
from app.integrations.providers import DeepgramSTT, GenericCalendarAdapter, ProviderConfigurationError, TwilioProvider
from app.schemas import ContactLinkRequest, InboundMessage, InboundResponse
from app.services.crm import CRMService
from app.services.db import (
    DatabaseEngine, database_org_context, database_public_ingress_context,
    database_unverified_public_context,
)
from app.services.knowledge_base import LocalKnowledgeBase
from app.services.store import ConversationStore

DEFAULT_ORGANIZATION_ID = "00000000-0000-4000-8000-000000000001"

settings = get_settings()
database_engine = DatabaseEngine(database_url=settings.database_url, database_path=settings.database_file)
store = ConversationStore(database_engine=database_engine)
crm = CRMService(seed_demo_data=settings.app_env.lower() == "development", database_engine=database_engine)
knowledge_base = LocalKnowledgeBase(Path("data/knowledge_base"), database_engine=database_engine, embedding_model=settings.embedding_model)
workflow = EliseWorkflow(store, knowledge_base, crm)
handlers = ChannelHandlers(store, workflow, crm)
twilio_provider = TwilioProvider()
deepgram_provider = DeepgramSTT()
calendar_adapter = GenericCalendarAdapter()


@asynccontextmanager
async def lifespan(app: FastAPI):
    gmail_poller = None
    gmail_task = None

    if (
        settings.inbound_email_provider.lower() == "gmail"
        and settings.gmail_inbound_configured
    ):
        gmail_poller = GmailInboxPoller(settings, handlers)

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
    # The deployed MVP uses Render's application logs. Disable native FastAPI
    # OpenTelemetry until a compatible provider/exporter is explicitly configured.
    telemetry={
        "tracing": False,
        "metrics": False,
        "logs": False,
        "operation_spans": False,
        "auto_configure": False,
    },
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "ALLOWED_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    ],
    # Permit the canonical production hostname and only this Vercel project's
    # deployment aliases. Do not broadly trust arbitrary *.vercel.app origins.
    allow_origin_regex=(
        r"^https://(?:elise-ai-frontend\.vercel\.app|"
        r"elise-ai-frontend(?:-[a-z0-9]+)?-2023tahasayyed-4050s-projects\.vercel\.app)$"
    ),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["*"],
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
        "email_configured": bool(settings.email_provider_api_key and settings.email_from),
        "vector_embeddings_available": bool(getattr(knowledge_base, "embedding_available", False)),
    }


@app.get("/crm", include_in_schema=False)
async def crm_dashboard():
    # The legacy server-rendered CRM page cannot access the Supabase session
    # stored by the Vercel frontend. Send users to the authenticated React CRM.
    frontend_url = os.getenv("FRONTEND_URL", "https://elise-ai-frontend.vercel.app").strip().rstrip("/")
    return RedirectResponse(url=f"{frontend_url}/dealer", status_code=307)


# Shared AI channel handlers: all three channels use the same graph and customer history.


async def _handle_server_channel(channel: str, payload: InboundMessage, organization_id: str):
    """Run a trusted public/provider event inside one server-resolved tenant."""
    org_token = database_org_context.set(organization_id)
    ingress_token = database_public_ingress_context.set(True)
    try:
        return await handlers.handle(channel, payload)
    finally:
        database_public_ingress_context.reset(ingress_token)
        database_org_context.reset(org_token)


def _valid_channel_sender(channel: str, sender: str) -> bool:
    value = (sender or "").strip()
    if channel == "email":
        return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value))
    digits = re.sub(r"\D", "", value)
    return 7 <= len(digits) <= 15


async def _handle_public_channel(
    channel: str,
    payload: InboundMessage,
    *,
    trusted_provider_event: bool = False,
):
    """Process a public enquiry only for a known, active tenant.

    Customer-controlled browser IDs are never trusted. Provider event IDs are
    retained only when this function is called by a token-authenticated webhook.
    """
    if not payload.organization_slug:
        raise HTTPException(status_code=422, detail="organization_slug is required")
    if not _valid_channel_sender(channel, payload.sender):
        raise HTTPException(status_code=422, detail="A valid sender email or phone number is required")

    with database_engine.connect() as conn:
        organization = conn.execute(
            "SELECT id, status FROM public.organizations WHERE slug = ?",
            (payload.organization_slug,),
        ).fetchone()
    if not organization:
        raise HTTPException(status_code=404, detail="Organization workspace not found")
    if organization.get("status") != "active":
        raise HTTPException(status_code=403, detail="This organization workspace is not active")

    organization_id = str(organization["id"])
    if payload.property_id:
        # A property selector is context, not authority: verify it belongs to
        # the tenant resolved from the public portal slug.
        with database_engine.connect() as conn:
            selected = conn.execute(
                "SELECT id FROM public.crm_properties WHERE id = ? AND organization_id = ?",
                (payload.property_id, organization_id),
            ).fetchone()
        if not selected:
            raise HTTPException(status_code=404, detail="Selected property was not found in this organization")

    if trusted_provider_event:
        safe_payload = payload.model_copy(update={
            "customer_id": None,
            "conversation_id": None,
            "public_session_token": None,
            "external_message_id": payload.external_message_id,
        })
        return await _handle_server_channel(channel, safe_payload, organization_id)

    # Browser IDs are never trusted. An unguessable token is issued once and
    # scoped to the tenant; only its SHA-256-derived customer key resumes the
    # same anonymous browser conversation. Entered phone/email values never
    # merge the visitor with another customer's verified identity.
    session_token = payload.public_session_token or secrets.token_urlsafe(48)
    customer_id = hashlib.sha256(
        f"{organization_id}:{session_token}".encode("utf-8")
    ).hexdigest()
    org_context = database_org_context.set(organization_id)
    ingress_context = database_public_ingress_context.set(True)
    unverified_context = database_unverified_public_context.set(True)
    try:
        safe_payload = payload.model_copy(update={
            "customer_id": customer_id,
            "conversation_id": None,
            "public_session_token": None,
            "external_message_id": None,
        })
        result = await _handle_server_channel(channel, safe_payload, organization_id)
        result["public_session_token"] = session_token
        return result
    finally:
        database_unverified_public_context.reset(unverified_context)
        database_public_ingress_context.reset(ingress_context)
        database_org_context.reset(org_context)

@app.post("/api/v1/channels/sms/inbound", response_model=InboundResponse)
async def sms_inbound(payload: InboundMessage):
    try:
        return await _handle_public_channel("sms", payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/channels/email/inbound", response_model=InboundResponse)
async def email_inbound(payload: InboundMessage):
    try:
        return await _handle_public_channel("email", payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/channels/voice/transcript", response_model=InboundResponse)
async def voice_transcript(payload: InboundMessage):
    try:
        return await _handle_public_channel("voice", payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/channels/voice/transcribe")
async def voice_transcribe(file: UploadFile = File(...)):
    allowed = {"audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp3", "audio/mp4", "audio/webm", "audio/ogg", "application/octet-stream"}
    if file.content_type and file.content_type not in allowed:
        raise HTTPException(status_code=415, detail="Unsupported audio content type")
    content = await file.read()
    if not content or len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Audio must be non-empty and no larger than 25 MB")
    try:
        return await deepgram_provider.transcribe(content, file.content_type or "application/octet-stream")
    except ProviderConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Speech transcription failed: {exc}") from exc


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


# Twilio webhook. Signature validation is mandatory whenever the provider is configured.
@app.post("/api/v1/webhooks/twilio/sms")
async def twilio_sms_webhook(request: Request):
    form = await request.form()
    data = {key: str(value) for key, value in form.items()}
    if not settings.twilio_auth_token:
        raise HTTPException(status_code=503, detail="Twilio webhook is disabled until TWILIO_AUTH_TOKEN is configured")
    signature = request.headers.get("X-Twilio-Signature")
    if settings.public_base_url:
        webhook_url = settings.public_base_url.rstrip("/") + request.url.path
        if request.url.query:
            webhook_url += "?" + request.url.query
    else:
        webhook_url = str(request.url)
    if not twilio_provider.validate_webhook(webhook_url, data, signature):
        raise HTTPException(status_code=403, detail="Invalid Twilio webhook signature")
    sender = data.get("From", "")
    body = data.get("Body", "")
    if not sender or not body or not _valid_channel_sender("sms", sender):
        raise HTTPException(status_code=422, detail="Twilio webhook is missing a valid From number or Body")
    payload = InboundMessage(sender=sender, text=body, external_message_id=data.get("MessageSid"))
    result = await _handle_server_channel("sms", payload, DEFAULT_ORGANIZATION_ID)
    # External SMS delivery is handled by the opt-in Twilio REST adapter; return valid empty TwiML.
    return Response(content="<?xml version=\"1.0\" encoding=\"UTF-8\"?><Response></Response>", media_type="application/xml")


@app.post("/api/v1/webhooks/email/inbound", response_model=InboundResponse)
async def email_webhook(payload: InboundMessage, authorization: str | None = Header(default=None)):
    if not settings.inbound_webhook_token:
        raise HTTPException(status_code=503, detail="Inbound email webhook is disabled until INBOUND_WEBHOOK_TOKEN is configured")
    expected = f"Bearer {settings.inbound_webhook_token}"
    if not hmac.compare_digest(authorization or "", expected):
        raise HTTPException(status_code=403, detail="Invalid inbound email webhook token")
    return await _handle_public_channel("email", payload, trusted_provider_event=True)


@app.post("/api/v1/webhooks/brevo/inbound")
async def brevo_inbound_webhook(request: Request):
    # Require a secret token for every inbound webhook request.
    token = settings.inbound_webhook_token

    if not token:
        raise HTTPException(
            status_code=503,
            detail="INBOUND_WEBHOOK_TOKEN is not configured"
        )

    authorization = request.headers.get("Authorization", "")
    expected = f"Bearer {token}"

    if not hmac.compare_digest(authorization, expected):
        raise HTTPException(
            status_code=403,
            detail="Invalid Brevo webhook token"
        )

    try:
        data = await request.json()
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="Invalid JSON payload"
        ) from exc

    items = data.get("items") if isinstance(data, dict) else None

    if not isinstance(items, list) or not items:
        raise HTTPException(
            status_code=422,
            detail="Brevo payload must contain a non-empty items array"
        )

    results = []
    skipped = 0

    for item in items:
        if not isinstance(item, dict):
            skipped += 1
            continue

        sender_data = item.get("From") or {}
        sender = sender_data.get("Address")

        message_text = (
            item.get("ExtractedMarkdownMessage")
            or item.get("RawTextBody")
            or ""
        )

        # Fallback if the sender supplied only HTML content.
        if not message_text and item.get("RawHtmlBody"):
            message_text = unescape(
                re.sub(r"<[^>]+>", " ", item["RawHtmlBody"])
            )

        if not sender or not message_text.strip():
            skipped += 1
            continue

        inbound_message = InboundMessage(
            sender=sender,
            display_name=sender_data.get("Name"),
            subject=item.get("Subject"),
            text=message_text.strip(),
            external_message_id=item.get("MessageId"),
        )

        if not _valid_channel_sender("email", sender):
            skipped += 1
            continue

        # Provider account currently maps to the default tenant. Configure an
        # explicit account-to-tenant mapping before enabling multiple dealers.
        result = await _handle_server_channel("email", inbound_message, DEFAULT_ORGANIZATION_ID)

        results.append({
            "message_id": item.get("MessageId"),
            "customer_id": result["customer_id"],
            "conversation_id": result["conversation_id"],
            "intent": result["intent"],
            "delivery": result["delivery"],
        })

    if not results:
        raise HTTPException(
            status_code=422,
            detail="No valid inbound emails found in the payload"
        )

    return {
        "status": "processed",
        "processed": len(results),
        "skipped": skipped,
        "results": results,
    }

# Authenticated user and tenant context for the dealer console.
@app.get("/api/v1/auth/me")
async def auth_me(_member: dict = Depends(require_org_member)):
    return {
        "user": {
            "id": _member["sub"],
            "email": _member.get("email"),
        },
        "organization": {
            "id": str(_member["organization_id"]),
            "name": _member["organization_name"],
            "role": _member["organization_role"],
        },
    }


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
async def public_properties(organization_slug: str = Query("legacy-elise", min_length=2, max_length=120)):
    """Public listing data for the selected dealer landing page; only available units are exposed."""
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


@app.post("/api/v1/crm/properties", status_code=201)
async def crm_create_property(
    payload: PropertyCreate,
    _member: dict = Depends(require_roles("owner", "admin", "manager")),
):
    try:
        return crm.create_property(payload.model_dump())
    except Exception as exc:
        logging.getLogger("uvicorn.error").exception("Could not create CRM property")
        raise HTTPException(status_code=500, detail="Could not create property") from exc


@app.post("/api/v1/crm/properties/{property_id}/units", status_code=201)
async def crm_create_property_unit(
    property_id: str,
    payload: UnitCreate,
    _member: dict = Depends(require_roles("owner", "admin", "manager")),
):
    try:
        result = crm.create_unit(property_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="Property not found in your organization")
    return result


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
        "email": {"provider": settings.email_provider, "configured": bool(settings.email_provider_api_key and settings.email_from)},
        "outbound_delivery_enabled": settings.auto_send_messages,
    }
