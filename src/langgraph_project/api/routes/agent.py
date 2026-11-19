from __future__ import annotations

from collections.abc import Generator, Sequence
import json
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy.orm import Session

from langgraph_project.api.schemas import (
    AgentAlert,
    AgentQueryRequest,
    AgentQueryResponse,
    AgentStep,
)
from langgraph_project.application.agent_tools import load_workspace_tools
from langgraph_project.application.api_execution_service import APIExecutionService
from langgraph_project.database.connection import session_scope
from langgraph_project.graph.builder import build_agent_graph
from langgraph_project.graph.llm import get_local_chat_model
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.processing.rule_engine import RuleDefinition, RuleEvaluator
from sqlalchemy import select

router = APIRouter(prefix="/agent", tags=["Agent"])


def get_db_session() -> Generator[Session, None, None]:
    """Provide scoped database session."""
    with session_scope() as session:
        yield session


def get_execution_service() -> APIExecutionService:
    """Provide APIExecutionService instance."""
    return APIExecutionService()


def get_chat_model() -> Any:
    """Provide active chat model (LM Studio by default)."""
    return get_local_chat_model()


def get_safety_rules(
    session: Session = Depends(get_db_session),
) -> dict[str, Sequence[RuleDefinition]]:
    """Provide active declarative safety rules (combining defaults and database metrics)."""
    rules_dict: dict[str, list[RuleDefinition]] = {
        "pressure_psi": [
            RuleDefinition(
                rule_id="p_crit",
                operator=">",
                threshold=4000.0,
                severity="CRITICAL",
                message="Downhole pressure exceeded safe 4000 PSI threshold!",
            ),
            RuleDefinition(
                rule_id="p_warn",
                operator=">",
                threshold=3500.0,
                severity="WARNING",
                message="Downhole pressure elevated above 3500 PSI.",
            ),
        ]
    }
    try:
        metrics = session.scalars(
            select(MetricDefinition).where(MetricDefinition.is_active.is_(True))
        ).all()
        for m in metrics:
            parsed = RuleEvaluator.parse_rules_from_metric(m)
            if parsed:
                if m.key in rules_dict:
                    rules_dict[m.key].extend(parsed)
                else:
                    rules_dict[m.key] = list(parsed)
    except Exception:
        pass
    return rules_dict


def _extract_steps_and_answer(messages: list[Any]) -> tuple[str, list[AgentStep]]:
    """Parse LangGraph messages history into structured steps and final answer."""
    steps: list[AgentStep] = []
    final_answer = ""

    for msg in messages:
        if isinstance(msg, HumanMessage):
            steps.append(AgentStep(step_type="human", content=str(msg.content)))
        elif isinstance(msg, AIMessage):
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    steps.append(
                        AgentStep(
                            step_type="tool_call",
                            tool_name=tc.get("name"),
                            tool_args=tc.get("args"),
                        )
                    )
            if msg.content:
                content_str = str(msg.content)
                steps.append(AgentStep(step_type="ai_thought", content=content_str))
                final_answer = content_str
        elif isinstance(msg, ToolMessage):
            tool_out: Any = msg.content
            if isinstance(tool_out, str):
                try:
                    tool_out = json.loads(tool_out)
                except Exception:
                    pass
            steps.append(
                AgentStep(
                    step_type="tool_result",
                    tool_name=getattr(msg, "name", None),
                    tool_output=tool_out,
                )
            )

    return final_answer, steps


@router.post("/query", response_model=AgentQueryResponse)
def execute_agent_query(
    request: AgentQueryRequest,
    session: Session = Depends(get_db_session),
    execution_service: APIExecutionService = Depends(get_execution_service),
    chat_model: Any = Depends(get_chat_model),
    safety_rules: dict[str, Sequence[RuleDefinition]] = Depends(get_safety_rules),
) -> AgentQueryResponse:
    """Execute LangGraph agent workflow with dynamic workspace tools and declarative safety guards."""
    try:
        tools = load_workspace_tools(
            session=session,
            workspace_id=request.workspace_id,
            execution_service=execution_service,
        )

        graph = build_agent_graph(
            model=chat_model,
            tools=tools,
            rules_by_metric=safety_rules,
        )

        initial_state = {
            "messages": [HumanMessage(content=request.prompt)],
            "workspace_id": request.workspace_id,
        }

        final_state = graph.invoke(initial_state)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Agent graph execution failed: {exc}",
        )

    final_answer, steps = _extract_steps_and_answer(final_state.get("messages", []))

    raw_alerts = final_state.get("alerts", [])
    alerts = [
        AgentAlert(
            rule_id=a["rule_id"],
            metric=a["metric"],
            observed_value=a["observed_value"],
            threshold=a["threshold"],
            severity=a["severity"],
            message=a["message"],
        )
        for a in raw_alerts
    ]

    return AgentQueryResponse(
        answer=final_answer or "Agent completed reasoning without final text.",
        workspace_id=request.workspace_id,
        steps=steps,
        alerts=alerts,
        has_critical_violation=bool(final_state.get("has_critical_violation", False)),
    )


def generate_agent_events(
    graph: Any,
    initial_state: dict[str, Any],
    workspace_id: uuid.UUID,
) -> Generator[str, None, None]:
    """Yield Server-Sent Events (SSE) representing agent execution steps."""
    yield f"data: {json.dumps({'event': 'start', 'prompt': initial_state['messages'][0].content, 'workspace_id': str(workspace_id)}, ensure_ascii=False)}\n\n"

    last_tools_results: list[dict[str, Any]] = []

    try:
        for chunk in graph.stream(initial_state, stream_mode="updates"):
            for node_name, node_update in chunk.items():
                if node_name == "agent":
                    messages = node_update.get("messages", [])
                    for msg in messages:
                        if isinstance(msg, AIMessage):
                            if msg.tool_calls:
                                for tc in msg.tool_calls:
                                    payload = {
                                        "event": "tool_call",
                                        "tool": tc.get("name"),
                                        "args": tc.get("args"),
                                    }
                                    yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                            if msg.content:
                                payload = {
                                    "event": "ai_message",
                                    "content": str(msg.content),
                                }
                                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

                elif node_name == "tools":
                    last_tools_results = []
                    messages = node_update.get("messages", [])
                    for msg in messages:
                        raw = getattr(msg, "content", "")
                        parsed_output = raw
                        if isinstance(raw, str):
                            try:
                                parsed_output = json.loads(raw)
                            except Exception:
                                parsed_output = raw
                        last_tools_results.append({
                            "tool_name": getattr(msg, "name", None),
                            "output": parsed_output,
                        })

                elif node_name == "process_and_guard":
                    alerts = node_update.get("alerts", [])
                    has_crit = node_update.get("has_critical_violation", False)
                    enriched_msgs = node_update.get("messages", [])

                    if last_tools_results:
                        for t_res in last_tools_results:
                            final_output = t_res["output"]
                            payload = {
                                "event": "tool_result",
                                "tool_name": t_res.get("tool_name"),
                                "tool_output": final_output,
                                "alerts": alerts,
                                "has_critical_violation": has_crit,
                            }
                            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                        last_tools_results = []
                    elif enriched_msgs:
                        for em in enriched_msgs:
                            raw = getattr(em, "content", "")
                            parsed = raw
                            if isinstance(raw, str):
                                try:
                                    parsed = json.loads(raw)
                                except Exception:
                                    parsed = raw
                            payload = {
                                "event": "tool_result",
                                "tool_name": getattr(em, "name", None),
                                "tool_output": parsed,
                                "alerts": alerts,
                                "has_critical_violation": has_crit,
                            }
                            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

        yield f"data: {json.dumps({'event': 'completed', 'workspace_id': str(workspace_id)}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
    except Exception as exc:
        err_payload = {"event": "error", "message": str(exc)}
        yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"


@router.post("/stream")
def stream_agent_query(
    request: AgentQueryRequest,
    session: Session = Depends(get_db_session),
    execution_service: APIExecutionService = Depends(get_execution_service),
    chat_model: Any = Depends(get_chat_model),
    safety_rules: dict[str, Sequence[RuleDefinition]] = Depends(get_safety_rules),
) -> StreamingResponse:
    """Stream LangGraph agent reasoning events as Server-Sent Events (SSE)."""
    tools = load_workspace_tools(
        session=session,
        workspace_id=request.workspace_id,
        execution_service=execution_service,
    )

    graph = build_agent_graph(
        model=chat_model,
        tools=tools,
        rules_by_metric=safety_rules,
    )

    initial_state = {
        "messages": [HumanMessage(content=request.prompt)],
        "workspace_id": request.workspace_id,
    }

    return StreamingResponse(
        generate_agent_events(graph, initial_state, request.workspace_id),
        media_type="text/event-stream",
    )
