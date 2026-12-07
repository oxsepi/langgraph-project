from __future__ import annotations

from decimal import Decimal
import json
import threading
from typing import Any, Callable, Sequence
from unittest.mock import MagicMock, patch
import uuid

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool
from pydantic import Field
import pytest

from langgraph_project.api.app import app
from langgraph_project.api.routes.agent import (
    _sse_chunk_to_ws_event,
    generate_agent_events,
    router as agent_router,
    stream_agent_query,
)
from langgraph_project.api.schemas import AgentQueryRequest
from langgraph_project.application.agent_tools import load_workspace_tools
from langgraph_project.application.api_execution_service import (
    APIExecutionResult,
    APIExecutionService,
)
from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
    APIParameter,
)
from langgraph_project.database.repositories.endpoint_repository import EndpointRepository
from langgraph_project.graph.builder import build_agent_graph
from langgraph_project.processing.rule_engine import RuleDefinition


class ScriptedChatModel(BaseChatModel):
    """Deterministic chat model for streaming tests."""
    responses: list[AIMessage]
    calls: list[list[Any]] = Field(default_factory=list)
    bound_tools: list[BaseTool] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted-stream-test"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        **kwargs: Any,
    ) -> ScriptedChatModel:
        self.bound_tools = list(tools)
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(messages)
        if not self.responses:
            raise RuntimeError("No remaining mock responses.")
        next_response = self.responses.pop(0)
        return ChatResult(generations=[ChatGeneration(message=next_response)])


def test_streaming_openapi_spec():
    """Verify POST /api/agent/stream is registered in OpenAPI schema."""
    schema = app.openapi()
    assert "/api/agent/stream" in schema["paths"]
    assert "post" in schema["paths"]["/api/agent/stream"]


def test_generate_agent_events_stream():
    """Verify step-by-step Server-Sent Events generation from graph execution."""
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_drilling_well_pressure",
        name="Get Downhole Pressure",
        description="Fetch downhole telemetry",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/wells/{well_id}/pressure",
        timeout_seconds=Decimal("10.0"),
    )
    param = APIParameter(
        name="well_id",
        location="path",
        data_type="string",
        is_required=True,
    )

    mock_session = MagicMock()
    mock_repo = MagicMock(spec=EndpointRepository)
    mock_repo.list_available_by_workspace.return_value = [endpoint]
    mock_repo.get_active_version.return_value = version
    mock_repo.list_parameters.return_value = [param]

    mock_execution_service = MagicMock(spec=APIExecutionService)
    mock_execution_service.execute.return_value = APIExecutionResult(
        execution_id=uuid.uuid4(),
        status="succeeded",
        data={"well_id": "W-104", "pressure_psi": 4450.0},
    )

    tools = load_workspace_tools(
        session=mock_session,
        workspace_id=workspace_id,
        execution_service=mock_execution_service,
        endpoint_repository_factory=lambda _: mock_repo,
    )

    model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{
                    "name": "get_drilling_well_pressure",
                    "args": {"well_id": "W-104"},
                    "id": "call_stream_1",
                }],
            ),
            AIMessage(content="Well W-104 pressure is 4450 PSI. Critical condition."),
        ]
    )

    safety_rules = {
        "pressure_psi": [
            RuleDefinition(
                rule_id="p_crit",
                operator=">",
                threshold=4000.0,
                severity="CRITICAL",
                message="Critical pressure alert",
            )
        ]
    }

    graph = build_agent_graph(
        model=model,
        tools=tools,
        rules_by_metric=safety_rules,
    )

    initial_state = {
        "messages": [HumanMessage(content="Check well W-104")],
        "workspace_id": workspace_id,
    }

    events = list(generate_agent_events(graph, initial_state, workspace_id))

    assert len(events) >= 5
    # First chunk is start event
    assert events[0].startswith("data: ")
    start_payload = json.loads(events[0].replace("data: ", "").strip())
    assert start_payload["event"] == "start"

    # Verify tool_call event
    event_payloads = [
        json.loads(e.replace("data: ", "").strip())
        for e in events
        if e.strip() != "data: [DONE]" and "{" in e
    ]
    event_types = [p["event"] for p in event_payloads]

    assert "start" in event_types
    assert "context_loaded" in event_types
    assert "node_started" in event_types
    assert "tool_call" in event_types
    assert "tool_executing" in event_types
    assert "tool_result" in event_types
    assert "guard_checked" in event_types
    assert "ai_message" in event_types
    assert "completed" in event_types

    # Verify live lifecycle order: node_started for agent comes before tool_call,
    # and guard_checked comes after tool_result
    assert event_types.index("start") < event_types.index("context_loaded")
    assert event_types.index("context_loaded") < event_types.index("node_started")
    assert event_types.index("node_started") < event_types.index("tool_call")
    assert event_types.index("tool_call") < event_types.index("tool_executing")
    assert event_types.index("tool_executing") < event_types.index("tool_result")
    assert event_types.index("tool_result") < event_types.index("guard_checked")

    # Last line is standard SSE termination signal
    assert events[-1] == "data: [DONE]\n\n"


def test_node_started_is_emitted_before_the_model_returns():
    """The live graph must see agent start while the model call is still blocked."""
    workspace_id = uuid.uuid4()
    release_model = threading.Event()
    agent_started = threading.Event()

    class BlockingChatModel(ScriptedChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            assert release_model.wait(timeout=3), "model was released before the test finished"
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    model = BlockingChatModel(responses=[AIMessage(content="Finished after the live event.")])
    graph = build_agent_graph(model=model, tools=[])
    initial_state = {
        "messages": [HumanMessage(content="Say hello")],
        "workspace_id": workspace_id,
    }

    def consume() -> None:
        for raw in generate_agent_events(graph, initial_state, workspace_id):
            if '"node_started"' in raw and '"node": "agent"' in raw:
                agent_started.set()

    worker = threading.Thread(target=consume, daemon=True)
    worker.start()
    try:
        assert agent_started.wait(timeout=2), "node_started was not streamed before the model returned"
    finally:
        release_model.set()
        worker.join(timeout=3)


def test_stream_agent_query_endpoint():
    """Verify stream_agent_query endpoint returns StreamingResponse with text/event-stream media type."""
    workspace_id = uuid.uuid4()
    request = AgentQueryRequest(
        prompt="Stream check for W-104",
        workspace_id=workspace_id,
    )

    mock_session = MagicMock()
    mock_service = MagicMock(spec=APIExecutionService)
    mock_model = ScriptedChatModel(responses=[AIMessage(content="Quick stream response")])

    with patch("langgraph_project.api.routes.agent.load_workspace_tools", return_value=[]):
        response = stream_agent_query(
            request=request,
            session=mock_session,
            execution_service=mock_service,
            chat_model=mock_model,
            safety_rules={},
        )

    assert response.media_type == "text/event-stream"
    assert response.headers.get("X-Accel-Buffering") == "no"
    assert "no-cache" in (response.headers.get("Cache-Control") or "")
    assert response.body_iterator is not None
    assert response.status_code == 200


def test_websocket_stream_route_registered_and_event_converter():
    """Verify /agent/ws/stream WebSocket route is mounted and SSE-to-WS event parsing works."""
    ws_paths = [getattr(r, "path", "") for r in agent_router.routes]
    assert "/agent/ws/stream" in ws_paths

    assert _sse_chunk_to_ws_event(": keepalive\n\n") is None
    assert _sse_chunk_to_ws_event("data: [DONE]\n\n") == {"event": "done"}
    assert _sse_chunk_to_ws_event('data: {"event": "node_started", "node": "planner"}\n\n') == {
        "event": "node_started",
        "node": "planner",
    }
