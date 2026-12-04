from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from email.header import decode_header, make_header
from email.utils import parseaddr
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from app.schemas import InboundMessage

logger = logging.getLogger("elise.gmail")
logger.setLevel(logging.INFO)

if not logger.handlers:
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s | %(levelname)s | %(message)s"
        )
    )
    logger.addHandler(console_handler)

logger.propagate = False

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


class HTMLToText(HTMLParser):
    """Convert an HTML email body into readable plain text."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in {"script", "style"}:
            self.skip_depth += 1
        elif tag in {"p", "div", "br", "li"} and self.skip_depth == 0:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style"} and self.skip_depth > 0:
            self.skip_depth -= 1
        elif tag in {"p", "div", "li"} and self.skip_depth == 0:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip_depth == 0:
            self.parts.append(data)

    def get_text(self) -> str:
        text = "".join(self.parts)
        text = re.sub(r"[ \t]+", " ", text)
        return re.sub(r"\n{3,}", "\n\n", text).strip()


def decode_header_value(value: str | None) -> str:
    """Decode an RFC 2047 email header value safely."""
    if not value:
        return ""

    try:
        return str(make_header(decode_header(value)))
    except (TypeError, ValueError, UnicodeError):
        return value


def decode_body(data: str) -> str:
    """Decode Gmail's URL-safe Base64 message body."""
    padding = "=" * (-len(data) % 4)
    raw = base64.urlsafe_b64decode(data + padding)
    return raw.decode("utf-8", errors="replace")


def walk_parts(part: dict[str, Any]):
    """Yield a MIME part and all of its nested child parts."""
    yield part
    for child in part.get("parts", []):
        yield from walk_parts(child)


def extract_email_body(payload: dict[str, Any]) -> str:
    """Prefer plain text; fall back to converting an HTML body."""
    plain_parts: list[str] = []
    html_parts: list[str] = []

    for part in walk_parts(payload):
        if part.get("filename"):
            continue

        body_data = part.get("body", {}).get("data")
        if not body_data:
            continue

        mime_type = part.get("mimeType", "").lower()
        try:
            content = decode_body(body_data)
        except (ValueError, UnicodeError):
            logger.warning("Could not decode a Gmail MIME body part")
            continue

        if mime_type == "text/plain":
            plain_parts.append(content)
        elif mime_type == "text/html":
            html_parts.append(content)

    if plain_parts:
        return "\n".join(plain_parts).strip()

    if html_parts:
        parser = HTMLToText()
        parser.feed("\n".join(html_parts))
        return parser.get_text()

    return ""


class GmailInboxPoller:
    """Poll Gmail and pass new messages to ELISE's shared email workflow."""

    def __init__(self, settings: Any, handlers: Any) -> None:
        self.settings = settings
        self.handlers = handlers

        project_root = Path(__file__).resolve().parents[2]
        self.state_file = project_root / "data" / "gmail_processed_ids.json"
        self.state_file.parent.mkdir(parents=True, exist_ok=True)

        self.processed_order = self._load_processed_ids()
        self.processed_ids = set(self.processed_order)

        self.stop_event = asyncio.Event()
        self.service = None

    def _load_processed_ids(self) -> list[str]:
        if not self.state_file.exists():
            return []

        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(item) for item in data[-5000:]]
        except (OSError, json.JSONDecodeError):
            logger.exception("Could not load Gmail processed-message state")

        return []

    def _save_processed_id(self, message_id: str) -> None:
        if message_id in self.processed_ids:
            return

        self.processed_order.append(message_id)
        self.processed_order = self.processed_order[-5000:]
        self.processed_ids = set(self.processed_order)

        temporary_file = self.state_file.with_suffix(".tmp")
        temporary_file.write_text(
            json.dumps(self.processed_order, indent=2),
            encoding="utf-8",
        )
        temporary_file.replace(self.state_file)

    def _build_service(self):
        credentials = Credentials(
            token=None,
            refresh_token=self.settings.gmail_refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=self.settings.gmail_client_id,
            client_secret=self.settings.gmail_client_secret,
            scopes=GMAIL_SCOPES,
        )

        # Refresh credentials before making the first Gmail API request.
        credentials.refresh(Request())

        return build(
            "gmail",
            "v1",
            credentials=credentials,
            cache_discovery=False,
        )

    def _list_messages(self) -> list[dict[str, str]]:
        response = (
            self.service.users()
            .messages()
            .list(
                userId="me",
                q=self.settings.gmail_search_query,
                maxResults=min(max(self.settings.gmail_max_results, 1), 100),
            )
            .execute()
        )
        return response.get("messages", [])

    def _get_message(self, message_id: str) -> dict[str, Any]:
        return (
            self.service.users()
            .messages()
            .get(
                userId="me",
                id=message_id,
                format="full",
            )
            .execute()
        )

    async def _process_message(self, gmail_id: str) -> None:
        message = await asyncio.to_thread(self._get_message, gmail_id)
        payload = message.get("payload", {})

        headers = {
            item.get("name", "").lower(): item.get("value", "")
            for item in payload.get("headers", [])
        }

        raw_from = decode_header_value(headers.get("from"))
        sender_name, sender_email = parseaddr(raw_from)
        sender_email = sender_email.strip().lower()

        if not sender_email:
            logger.warning("Skipping Gmail message without a sender: %s", gmail_id)
            self._save_processed_id(gmail_id)
            return

        account_email = (self.settings.gmail_account_email or "").strip().lower()
        if sender_email == account_email:
            self._save_processed_id(gmail_id)
            return

        subject = decode_header_value(headers.get("subject"))
        body = extract_email_body(payload)

        if not body:
            logger.warning("Skipping Gmail message with no readable body: %s", gmail_id)
            self._save_processed_id(gmail_id)
            return

        inbound_message = InboundMessage(
            sender=sender_email,
            display_name=decode_header_value(sender_name) or sender_email,
            subject=subject or "Customer email",
            text=body[:12000],
            external_message_id=f"gmail:{gmail_id}",
        )

        result = await self.handlers.handle("email", inbound_message)

        # Record the Gmail ID only after ELISE has handled the message.
        self._save_processed_id(gmail_id)

        logger.info(
            "Processed Gmail message from %s | customer=%s | conversation=%s | delivery=%s",
            sender_email,
            result.get("customer_id"),
            result.get("conversation_id"),
            result.get("delivery"),
        )

    async def poll_once(self) -> None:
        if self.service is None:
            self.service = await asyncio.to_thread(self._build_service)

        messages = await asyncio.to_thread(self._list_messages)

        for item in messages:
            gmail_id = item.get("id")
            if not gmail_id or gmail_id in self.processed_ids:
                continue

            try:
                await self._process_message(gmail_id)
            except Exception:
                logger.exception(
                    "Failed to process Gmail message ID %s; it will be retried",
                    gmail_id,
                )

    async def run_forever(self) -> None:
        interval = max(self.settings.gmail_poll_interval_seconds, 15)
        logger.info("ELISE Gmail poller started. Interval=%s seconds", interval)

        while not self.stop_event.is_set():
            try:
                await self.poll_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Gmail polling failed. ELISE will retry.")

            try:
                await asyncio.wait_for(self.stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue

        logger.info("ELISE Gmail poller stopped.")

    def stop(self) -> None:
        self.stop_event.set()
