from __future__ import annotations

import re
from difflib import SequenceMatcher
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.integrations.providers import EdgeTTS, GenericCalendarAdapter
from app.services.knowledge_base import LocalKnowledgeBase
from app.services.store import ConversationStore
from app.services.crm import CRMService
import logging
logger = logging.getLogger(__name__)


def _normalize_inventory_text(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").casefold()))


def _inventory_name_match_score(name: str, message: str) -> float:
    """Compare a CRM name against message word windows to tolerate small typos."""
    target = _normalize_inventory_text(name)
    words = _normalize_inventory_text(message).split()
    if not target or not words:
        return 0.0
    target_words = target.split()
    if target in " ".join(words):
        return 1.0
    width = len(target_words)
    best = 0.0
    for start in range(max(1, len(words) - width + 1)):
        for size in range(max(1, width - 1), min(len(words) - start, width + 1) + 1):
            candidate = " ".join(words[start:start + size])
            best = max(best, SequenceMatcher(None, target, candidate).ratio())
    return best
class OrchestratorRouterAgent:
    """Normalizes inbound channel events and chooses the next graph route."""
    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        channel = state.get("channel", "sms")
        text = (state.get("message") or "").strip()
        if not text:
            raise ValueError("Inbound message is empty")
        return {
            "route": "voice" if channel == "voice" else "digital",
            "channel": channel,
            "session_key": f"{state.get('customer_id')}:{state.get('conversation_id')}",
        }


class IntentParserRAGAgent:
    """Determines intent, extracts explicit booking details and retrieves evidence."""
    def __init__(self, knowledge_base: LocalKnowledgeBase, crm_service: CRMService | None = None):
        self.knowledge_base = knowledge_base
        self.crm_service = crm_service

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        text = state["message"]
        lower = text.lower()
        booking_change = any(term in lower for term in ("cancel", "reschedule", "change my visit", "change appointment"))
        booking_negated = bool(re.search(
            r"\b(?:do not want to|don't want to|dont want to|do not need to|don't need to|dont need to|"
            r"do not|don't|dont|not looking to|not interested in|no need to)\s+(?:book|schedule|arrange|make)\b"
            r"|\bno\s+(?:booking|appointment)\b"
            r"|\bnot\s+(?:booking|scheduling)\b",
            lower,
        ))
        has_booking_intent = any(term in lower for term in ("book", "schedule", "visit", "tour", "appointment", "showing"))
        selected_property_id = state.get("selected_property_id")
        has_property_intent = bool(selected_property_id) or any(term in lower for term in ("rent", "price", "cost", "available", "availability", "bedroom", "bhk", "apartment", "unit", "property", "deposit", "locality"))

        if booking_change:
            intent = "appointment_change"
        elif has_booking_intent and not booking_negated:
            intent = "schedule_visit"
        elif has_property_intent or (has_booking_intent and booking_negated):
            intent = "property_question"
        else:
            intent = "general"
        match = re.search(r"\b(20\d{2}-\d{2}-\d{2})[ T](\d{2}:\d{2})\b", text)
        booking_datetime = None
        if match:
            try:
                booking_datetime = datetime.strptime(f"{match.group(1)} {match.group(2)}", "%Y-%m-%d %H:%M").isoformat(timespec="minutes")
            except ValueError:
                pass
        knowledge = self.knowledge_base.retrieve(text, top_k=5)
        customer_preferences = {}

        if self.crm_service:
            try:
                # Only inbound messages represent customer-provided preferences.
                previous_customer_messages = [
                    item.get("body", "")
                    for item in state.get("history", [])
                    if item.get("direction") == "inbound"
                ]
        
                preference_text = "\n".join(
                    previous_customer_messages + [text]
                )
        
                extracted = self.extract_customer_preferences(
                    preference_text
                )
        
                if extracted:
                    self.crm_service.update_customer_preferences(
                        state["customer_id"],
                        extracted
                    )
        
                customer_preferences = (
                    self.crm_service.get_customer_preferences(
                        state["customer_id"]
                    )
                )
        
            except Exception:
                logger.exception(
                    "Customer preference extraction or persistence failed"
                )
        resource_key = "leasing_team:general"
        inventory_context = []
        properties = []
        if self.crm_service and intent in {"property_question", "schedule_visit"}:
            try:
                properties = self.crm_service.list_properties()
            except Exception:
                logger.exception("Could not retrieve tenant property inventory")

        # Resolve named properties/localities against this tenant's inventory. Minor
        # spelling differences (for example, Pallava vs Pallavi) are tolerated, but
        # a named place that cannot be matched must never fall back to unrelated stock.
        if properties and intent == "property_question":
            if selected_property_id:
                matched = [prop for prop in properties if str(prop.get("id")) == str(selected_property_id)]
            else:
                scored = []
                for prop in properties:
                    name_score = _inventory_name_match_score(prop.get("name", ""), text)
                    locality_score = _inventory_name_match_score(prop.get("locality", ""), text)
                    score = max(name_score, locality_score)
                    if score >= 0.78:
                        scored.append((score, prop))
                matched = [prop for _, prop in sorted(scored, key=lambda item: item[0], reverse=True)]

                if not matched:
                    preferred_locality = customer_preferences.get("preferred_locality") or ""
                    if preferred_locality:
                        matched = [
                            prop for prop in properties
                            if _normalize_inventory_text(prop.get("locality")) == _normalize_inventory_text(preferred_locality)
                        ]

                # If the customer explicitly names a place after a location preposition,
                # do not show unrelated properties when that place is not in inventory.
                requested_place = re.search(
                    r"\\b(?:in|at|near|around|for)\\s+([a-z][a-z0-9]*(?:[\\s-]+[a-z0-9]+){0,4})",
                    lower,
                )
                if not matched and not requested_place:
                    matched = [prop for prop in properties if prop.get("available_units", 0) > 0]

            for prop in matched[:5]:
                units = []
                for unit in prop.get("units", []):
                    units.append({
                        "unit_code": unit.get("unit_code"),
                        "bedrooms": unit.get("bedrooms"),
                        "bathrooms": unit.get("bathrooms"),
                        "area_sqft": unit.get("area_sqft"),
                        "monthly_rent_inr": unit.get("monthly_rent"),
                        "availability": unit.get("availability"),
                        "floor_number": unit.get("floor_number"),
                    })
                inventory_context.append({
                    "property_id": prop.get("id"),
                    "property_name": prop.get("name"),
                    "locality": prop.get("locality"),
                    "description": prop.get("description"),
                    "units": units,
                })

        # Resolve a named property or unit against the CRM inventory when possible.
        if self.crm_service and intent == "schedule_visit":
            try:
                for property_item in properties or self.crm_service.list_properties():
                    names = [str(property_item.get("name", "")).lower(), str(property_item.get("locality", "")).lower()]
                    if selected_property_id and str(property_item.get("id")) == str(selected_property_id):
                        resource_key = f"property:{property_item['id']}"
                        break
                    if any(name and name in lower for name in names):
                        resource_key = f"property:{property_item['id']}"
                        for unit in property_item.get("units", []):
                            if str(unit.get("unit_code", "")).lower() in lower:
                                resource_key = f"unit:{unit['id']}"
                                break
                        break
            except Exception:
                # Do not stop a conversation when the CRM inventory is temporarily unavailable.
                logger.exception("Could not resolve booking resource from CRM inventory")
        return {
            "intent": intent,
            "booking_datetime": booking_datetime,
            "knowledge": knowledge,
            "resource_key": resource_key,
            "customer_preferences": customer_preferences,
            "inventory_context": inventory_context,
        }
    
    def extract_customer_preferences(self, text):
        lower = text.lower()
        preferences = {}

        # Bedroom preference: 2BHK, 2 BHK, 2-bedroom, two bedrooms.
        bedroom_matches = list(re.finditer(
            r"\b(1|2|3|4|5|one|two|three|four|five)"
            r"\s*-?\s*(?:bhk|bedrooms?)\b",
            lower
        ))

        if bedroom_matches:
            bedroom_words = {
                "one": 1,
                "two": 2,
                "three": 3,
                "four": 4,
                "five": 5,
            }

            value = bedroom_matches[-1].group(1)
            preferences["preferred_bedrooms"] = (
                bedroom_words.get(value, int(value))
                if value.isdigit()
                else bedroom_words[value]
            )

        # Match localities from the existing CRM property inventory.
        if self.crm_service:
            try:
                properties = self.crm_service.list_properties()
                locality_matches = []

                for prop in properties:
                    locality = str(prop.get("locality") or "").strip()

                    if not locality:
                        continue

                    for match in re.finditer(
                        rf"(?<!\w){re.escape(locality.lower())}(?!\w)",
                        lower
                    ):
                        locality_matches.append(
                            (match.start(), locality)
                        )

                if locality_matches:
                    preferences["preferred_locality"] = max(
                        locality_matches,
                        key=lambda item: item[0]
                    )[1]

            except Exception:
                logger.exception("Could not extract customer locality")

        # Furnishing preference.
        furnishing_matches = list(re.finditer(
            r"\b(semi[- ]furnished|fully furnished|unfurnished|furnished)\b",
            lower
        ))

        if furnishing_matches:
            value = furnishing_matches[-1].group(1)

            if value.startswith("semi"):
                value = "semi-furnished"

            preferences["furnishing_preference"] = value

        # Budget extraction: ₹ amounts, lakh and crore expressions.
        budget_matches = list(re.finditer(
            r"(?:(₹|rs\.?)\s*)?"
            r"(\d[\d,]*(?:\.\d+)?)\s*"
            r"(crores?|cr|lakhs?|lacs?|lac|thousand|k)?",
            lower
        ))

        scales = {
            "crore": 10_000_000,
            "crores": 10_000_000,
            "cr": 10_000_000,
            "lakh": 100_000,
            "lakhs": 100_000,
            "lac": 100_000,
            "lacs": 100_000,
            "thousand": 1_000,
            "k": 1_000,
        }

        for match in budget_matches:
            currency, raw_amount, unit = match.groups()
            context = lower[
                max(0, match.start() - 35):
                match.end() + 35
            ]

            if not unit and not currency:
                continue

            amount = float(raw_amount.replace(",", ""))

            multiplier = scales.get(unit or "", 1)
            budget_amount = int(amount * multiplier)

            if budget_amount <= 0:
                continue

            if re.search(r"\b(rent|rental|monthly|per month)\b", context):
                budget_type = "monthly_rent"
            elif (
                re.search(
                    r"\b(buy|buying|purchase|purchasing|for sale)\b",
                    context
                )
                or unit in ("crore", "crores", "cr")
            ):
                budget_type = "purchase"
            else:
                budget_type = "unspecified"

            preferences.update({
                "budget_amount": budget_amount,
                "budget_currency": "INR",
                "budget_type": budget_type,
            })

        return preferences

class SystemIntegrationToolActionAgent:
    """Executes only explicit, validated actions through approved service adapters."""
    def __init__(self, store: ConversationStore):
        self.store = store
        self.calendar = GenericCalendarAdapter()

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        if state.get("intent") != "schedule_visit":
            return {"action_result": {"status": "not_requested"}}
        starts_at = state.get("booking_datetime")
        if not starts_at:
            return {"action_result": {"status": "needs_details"}}
        # A unit/property/employee key may be passed by a future CRM tool resolver.
        resource_key = state.get("resource_key") or "leasing_team:general"
        result = self.store.book_appointment(
            customer_id=state["customer_id"],
            conversation_id=state["conversation_id"],
            starts_at=starts_at,
            purpose="property_visit",
            resource_key=resource_key,
        )
        if result.get("status") == "confirmed":
            try:
                calendar_result = await self.calendar.create_event({
                    "summary": "Elise AI property viewing",
                    "start": result["starts_at"],
                    "time_zone": get_settings().timezone,
                    "resource_key": resource_key,
                    "customer_id": state["customer_id"],
                    "conversation_id": state["conversation_id"],
                })
            except Exception as exc:
                calendar_result = {"status": "failed", "reason": str(exc)}
            result["calendar_sync"] = calendar_result
        return {"action_result": result}


class RealTimeVoiceSynthesisAgent:
    """Voice-channel response renderer using Edge TTS."""

    def __init__(self):
        self.settings = get_settings()
        self.tts = EdgeTTS()

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        if state.get("channel") != "voice":
            return {"voice_output": {"status": "not_applicable"}}

        if not self.settings.voice_tts_enabled:
            return {
                "voice_output": {
                    "status": "disabled",
                    "text": state.get("response", ""),
                }
            }

        audio_id = str(uuid.uuid4())
        output = Path("data/audio") / f"{audio_id}.mp3"

        try:
            path = await self.tts.synthesize(
                state.get("response", ""),
                output,
            )

            return {
                "voice_output": {
                    "status": "synthesized",
                    "audio_id": audio_id,
                    "audio_path": str(path),
                }
            }

        except Exception as exc:
            return {
                "voice_output": {
                    "status": "failed",
                    "error": str(exc),
                    "text": state.get("response", ""),
                }
            }