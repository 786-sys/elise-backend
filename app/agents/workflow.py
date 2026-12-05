from __future__ import annotations

from typing import Any, TypedDict
from app.agents.llm import ResponseModel
from app.agents.roles import (
    OrchestratorRouterAgent,
    IntentParserRAGAgent,
    SystemIntegrationToolActionAgent,
    RealTimeVoiceSynthesisAgent,
)
from app.services.knowledge_base import LocalKnowledgeBase
from app.services.store import ConversationStore
from app.services.crm import CRMService

try:
    from langgraph.graph import StateGraph, START, END
except ImportError:
    StateGraph = START = END = None


class EliseState(TypedDict, total=False):
    customer_id: str
    conversation_id: str
    channel: str
    message: str
    history: list[dict[str, Any]]
    route: str
    session_key: str
    intent: str
    booking_datetime: str | None
    resource_key: str
    selected_property_id: str
    knowledge: list[dict[str, str]]
    customer_preferences: dict[str, Any]
    inventory_context: list[dict[str, Any]]
    action_result: dict[str, Any]
    response: str
    voice_output: dict[str, Any]


class _SequentialFallbackGraph:
    """Local test fallback; production installs and runs the LangGraph dependency."""
    def __init__(self, nodes):
        self.nodes = nodes

    async def ainvoke(self, state):
        result = dict(state)
        for node in self.nodes:
            result.update(await node(result))
        return result


class EliseWorkflow:
    """One shared state graph used by SMS, email and voice adapters."""
    def __init__(self, store: ConversationStore, knowledge_base: LocalKnowledgeBase, crm_service: CRMService | None = None):
        self.store = store
        self.knowledge_base = knowledge_base
        self.router = OrchestratorRouterAgent()
        self.intent_agent = IntentParserRAGAgent(knowledge_base, crm_service)
        self.tool_agent = SystemIntegrationToolActionAgent(store)
        self.voice_agent = RealTimeVoiceSynthesisAgent()
        self.response_model = ResponseModel()
        nodes = [
            self.router.run,
            self.intent_agent.run,
            self.tool_agent.run,
            self.response_generator,
            self.voice_agent.run,
        ]
        if StateGraph:
            builder = StateGraph(EliseState)
            builder.add_node("orchestrator_router", self.router.run)
            builder.add_node("intent_parser_rag", self.intent_agent.run)
            builder.add_node("system_integration_tool_action", self.tool_agent.run)
            builder.add_node("response_generator", self.response_generator)
            builder.add_node("real_time_voice_synthesis", self.voice_agent.run)
            builder.add_edge(START, "orchestrator_router")
            builder.add_edge("orchestrator_router", "intent_parser_rag")
            builder.add_edge("intent_parser_rag", "system_integration_tool_action")
            builder.add_edge("system_integration_tool_action", "response_generator")
            builder.add_edge("response_generator", "real_time_voice_synthesis")
            builder.add_edge("real_time_voice_synthesis", END)
            self.graph = builder.compile()
        else:
            self.graph = _SequentialFallbackGraph(nodes)

    async def response_generator(self, state: EliseState) -> dict:
        return {"response": await self.response_model.respond(state)}

    async def ainvoke(self, state: EliseState) -> EliseState:
        return await self.graph.ainvoke(state)
