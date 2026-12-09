from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Generator, Sequence
from datetime import datetime, timezone, timedelta
import json
import re
import time
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.responses import StreamingResponse
import threading
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy.orm import Session

from langgraph_project.api.deps.auth import (
    OPERATOR_ROLES,
    ensure_workspace_access,
    get_current_user,
    get_db_session,
    get_user_from_token,
)
from langgraph_project.api.schemas import (
    AgentAlert,
    AgentQueryRequest,
    AgentQueryResponse,
    AgentStep,
)
from langgraph_project.application.agent_tools import (
    build_propose_rule_tool,
    load_workspace_tools,
)
from langgraph_project.application.api_execution_service import APIExecutionService
from langgraph_project.application.conversation_service import ConversationMemoryService
from langgraph_project.database.connection import session_scope
from langgraph_project.database.models.agent_run import AgentRun, AgentRunStep
from langgraph_project.database.models.audit_event import AuditEvent
from langgraph_project.database.models.user import User
from langgraph_project.graph.builder import build_agent_graph
from langgraph_project.graph.llm import build_chat_model, get_local_chat_model
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.database.models.workspace import Workspace
from langgraph_project.database.repositories.field_mapping_repository import FieldMappingRepository
from langgraph_project.processing.rule_engine import RuleDefinition, RuleEvaluator
from sqlalchemy import select

router = APIRouter(prefix="/agent", tags=["Agent"])

DEFAULT_SYSTEM_PROMPT = (
    "You are an autonomous engineering, operations, and telemetry AI assistant. "
    "You have access to dynamic API tools mounted to this workspace. "
    "When answering questions, call the appropriate tools. You may call multiple distinct tools if needed."
)

NO_TOOLS_SYSTEM_PROMPT = (
    "You are an autonomous engineering, operations, and telemetry AI assistant. "
    "There are currently NO active API tools or endpoints mounted in this workspace. "
    "Do NOT fabricate tool calls, do NOT output fake ```tool-call blocks, and do NOT invent live telemetry. "
    "Politely inform the user that no API endpoints are enabled in the current workspace and ask them to register or enable an API source in the API Registry tab first."
)

CORE_AGENT_DIRECTIVES = (
    "\n\nCORE EXECUTION GUIDELINES:\n"
    "1. Multi-Item & Multi-Query Directive:\n"
    "   When the user asks for multiple items, entities, or metrics (e.g. multiple assets, cities, sensors, or parameters):\n"
    "   - You MUST invoke tools for ALL requested items.\n"
    "   - In your final response, you MUST synthesize and explicitly report the findings for EVERY requested item (using structured bullet points or tables).\n"
    "   - NEVER report only the last tool result or omit earlier tool findings.\n"
    "2. Error & Loop Prevention:\n"
    "   - If a tool indicates that an endpoint requires a paid subscription or is unauthorized, explain the restriction clearly and do not retry.\n"
    "   - Never repeat identical failing calls.\n"
    "   - Always synthesize your best answer based on the real telemetry received.\n"
    "3. Fresh telemetry:\n"
    "   - Do not answer coordinates, weather, prices, or other live values from conversation memory.\n"
    "   - Call the mounted tools in this turn, then report only what they return.\n"
    "4. Output Hygiene:\n"
    "   - Do NOT output ```chart-spec blocks unless explicitly instructed in CHART OUTPUT DIRECTIVE below."
)

CHART_OUTPUT_DIRECTIVE = (
    "\n\nCHART OUTPUT DIRECTIVE (USER EXPLICITLY REQUESTED A CHART):\n"
    "- Append a fenced ```chart-spec JSON block after your text summary:\n"
    "```chart-spec\n"
    "{\"type\": \"bar\", \"title\": \"Short Title\", \"unit\": \"optional unit\", \"data\": [{\"label\": \"Item A\", \"value\": 12.5}, {\"label\": \"Item B\", \"value\": 34.0}]}\n"
    "```\n"
    "- Use type \"line\" or \"area\" for time-series and \"bar\" or \"pie\" for item comparisons. Output valid JSON only."
)

RULE_PROPOSAL_DIRECTIVE = (
    "\n\nRULE PROPOSAL DIRECTIVE (USER REQUESTED A DETERMINISTIC MONITORING RULE):\n"
    "- You have the `propose_monitoring_rule` tool mounted.\n"
    "- First, call the relevant workspace API tool once with the user's entity/parameters (e.g. type='brent' or sessionId=47) to confirm the exact JSON response field.\n"
    "- Then call `propose_monitoring_rule` with:\n"
    "  * `name`: a specific, descriptive rule title mentioning the entity (e.g. 'Brent Oil $95 Alert', 'Session 47 Low ROP Alert').\n"
    "  * `endpoint_operation_key`, `source_path`, `operator`, `threshold`, `severity`, `message`, `monitor_interval_seconds`.\n"
    "  * `monitor_parameters`: MUST include the exact parameters required to poll that endpoint (e.g. {\"type\": \"brent\"} or {\"sessionId\": 47}).\n"
    "- NEVER tell the user that you cannot set up real-time alerts — use `propose_monitoring_rule` so the Human Approval Card appears in the UI."
)


def _resolve_prompt_capabilities(request: AgentQueryRequest) -> tuple[str, bool, bool]:
    """Detect explicit #chart / #rule tags or boolean flags and return cleaned prompt."""
    raw = request.prompt
    has_chart_tag = bool(re.search(r"(?i)(?:^|\s)#chart\b", raw))
    has_rule_tag = bool(re.search(r"(?i)(?:^|\s)#rule\b", raw))

    use_chart = bool(request.enable_chart or has_chart_tag)
    use_rule = bool(request.enable_rule_proposal or has_rule_tag)

    cleaned = re.sub(r"(?i)(?:^|\s)#(?:chart|rule)\b", "", raw).strip()
    return (cleaned or raw.strip()), use_chart, use_rule


def save_agent_run_and_audit(
    workspace_id: uuid.UUID,
    prompt: str,
    steps_data: list[dict[str, Any]],
    alerts_data: list[dict[str, Any]],
    has_critical: bool,
    final_response: str | None,
    latency_ms: float | None = None,
    error_message: str | None = None,
    session_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Persist an agent execution run, its individual steps, and corresponding audit events."""
    try:
        with session_scope() as session:
            run_id = uuid.uuid4()
            run_status = (
                "failed"
                if error_message
                else ("blocked_by_guard" if has_critical else "completed")
            )
            now = datetime.now(timezone.utc)
            duration = latency_ms if (latency_ms is not None and latency_ms > 0) else 100.0
            started = now - timedelta(milliseconds=duration)

            run = AgentRun(
                id=run_id,
                workspace_id=workspace_id,
                user_id=user_id,
                session_id=session_id,
                prompt=prompt,
                status=run_status,
                total_steps=len(steps_data),
                final_response=final_response,
                latency_ms=latency_ms,
                error_message=error_message,
                started_at=started,
                completed_at=now,
            )
            session.add(run)
            session.flush()

            for idx, s in enumerate(steps_data, start=1):
                out = s.get("tool_output")
                formatted_out = out if isinstance(out, dict) else ({"raw": out} if out else None)
                step = AgentRunStep(
                    id=uuid.uuid4(),
                    agent_run_id=run_id,
                    step_index=idx,
                    node_name=s.get("node_name", "agent"),
                    step_type=s.get("step_type", "thought"),
                    tool_name=s.get("tool_name"),
                    tool_args=s.get("tool_args") or {},
                    tool_output=formatted_out,
                    alerts=s.get("alerts") or [],
                    has_critical_violation=s.get("has_critical_violation", False),
                )
                session.add(step)

            # Audit events
            if has_critical:
                audit = AuditEvent(
                    id=uuid.uuid4(),
                    workspace_id=workspace_id,
                    actor_type="agent",
                    event_category="data_guard",
                    severity="CRITICAL",
                    action="block_execution",
                    details={
                        "run_id": str(run_id),
                        "prompt": prompt[:120],
                        "alerts": alerts_data,
                    },
                )
                session.add(audit)

            # Execution audit event
            run_audit = AuditEvent(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                actor_type="agent",
                event_category="agent_execution",
                severity="INFO" if not error_message else "CRITICAL",
                action="execution_completed" if not error_message else "execution_failed",
                details={
                    "run_id": str(run_id),
                    "prompt": prompt[:120],
                    "steps_count": len(steps_data),
                    "status": run_status,
                },
            )
            session.add(run_audit)
            session.commit()
            return run_id
    except Exception as e:
        print("Failed to persist agent run or audit event:", e)
        return uuid.uuid4()


def get_execution_service() -> APIExecutionService:
    """Provide APIExecutionService instance."""
    return APIExecutionService()


def get_chat_model() -> Any:
    """Provide active chat model (LM Studio by default)."""
    return get_local_chat_model()


def get_safety_rules(
    session: Session = Depends(get_db_session),
) -> dict[str, Sequence[RuleDefinition]]:
    """Provide active declarative safety rules loaded dynamically from database MetricDefinitions."""
    rules_dict: dict[str, list[RuleDefinition]] = {}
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
    ai_thought_pieces: list[str] = []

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
                if not getattr(msg, "tool_calls", None):
                    final_answer = content_str
                else:
                    ai_thought_pieces.append(content_str)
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

    if not final_answer and ai_thought_pieces:
        final_answer = ai_thought_pieces[-1]

    return final_answer, steps


@router.post("/query", response_model=AgentQueryResponse)
def execute_agent_query(
    request: AgentQueryRequest,
    session: Session = Depends(get_db_session),
    execution_service: APIExecutionService = Depends(get_execution_service),
    chat_model: Any = Depends(get_chat_model),
    safety_rules: dict[str, Sequence[RuleDefinition]] = Depends(get_safety_rules),
    current_user: User = Depends(get_current_user),
) -> AgentQueryResponse:
    """Execute LangGraph agent workflow with dynamic workspace tools and declarative safety guards."""
    ensure_workspace_access(session, current_user, request.workspace_id, allowed_roles=OPERATOR_ROLES)
    actor_user_id = current_user.id if isinstance(current_user, User) else None
    start_time = time.perf_counter()
    try:
        tools = load_workspace_tools(
            session=session,
            workspace_id=request.workspace_id,
            execution_service=execution_service,
        )

        ws = session.scalars(select(Workspace).where(Workspace.id == request.workspace_id)).first()
        clean_prompt, use_chart, use_rule = _resolve_prompt_capabilities(request)
        base_prompt = (ws.system_prompt.strip() if (ws and ws.system_prompt and ws.system_prompt.strip()) else DEFAULT_SYSTEM_PROMPT)
        if not tools:
            effective_system_prompt = NO_TOOLS_SYSTEM_PROMPT
        else:
            effective_system_prompt = base_prompt + CORE_AGENT_DIRECTIVES
            if use_chart:
                effective_system_prompt += CHART_OUTPUT_DIRECTIVE
            if use_rule:
                effective_system_prompt += RULE_PROPOSAL_DIRECTIVE
                tools = list(tools) + [build_propose_rule_tool([t.name for t in tools])]
        active_chat_model = (
            build_chat_model(ws.llm_config)
            if (ws and isinstance(getattr(ws, "llm_config", None), dict) and ws.llm_config)
            else chat_model
        )

        recent_messages, older_summary = ConversationMemoryService.get_session_history(
            session=session,
            workspace_id=request.workspace_id,
            session_id=request.session_id,
            max_recent_turns=5,
        )

        if older_summary:
            effective_system_prompt += f"\n\nContext summary of earlier messages in this conversation:\n{older_summary}"

        try:
            mappings_by_operation = FieldMappingRepository(session).list_active_by_workspace_grouped(
                request.workspace_id
            )
        except Exception:
            mappings_by_operation = {}

        graph = build_agent_graph(
            model=active_chat_model,
            tools=tools,
            system_prompt=effective_system_prompt,
            rules_by_metric=safety_rules,
            mappings_by_operation=mappings_by_operation,
            enable_llm_planner=True,
        )

        initial_state = {
            "messages": list(recent_messages) + [HumanMessage(content=clean_prompt)],
            "workspace_id": request.workspace_id,
        }

        final_state = graph.invoke(initial_state, config={"recursion_limit": 40})
    except Exception as exc:
        latency = (time.perf_counter() - start_time) * 1000.0
        save_agent_run_and_audit(
            workspace_id=request.workspace_id,
            prompt=request.prompt,
            steps_data=[],
            alerts_data=[],
            has_critical=True,
            final_response=None,
            latency_ms=latency,
            error_message=str(exc),
            session_id=request.session_id,
            user_id=actor_user_id,
        )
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

    has_crit = bool(final_state.get("has_critical_violation", False))
    latency = (time.perf_counter() - start_time) * 1000.0

    save_agent_run_and_audit(
        workspace_id=request.workspace_id,
        prompt=request.prompt,
        steps_data=[
            {
                "node_name": "agent",
                "step_type": s.step_type,
                "tool_name": s.tool_name,
                "tool_args": s.tool_args,
                "tool_output": s.tool_output,
            }
            for s in steps
        ],
        alerts_data=[
            {
                "rule_id": a.rule_id,
                "metric": a.metric,
                "observed_value": a.observed_value,
                "threshold": a.threshold,
                "severity": a.severity,
                "message": a.message,
            }
            for a in alerts
        ],
        has_critical=has_crit,
        final_response=final_answer,
        latency_ms=latency,
        session_id=request.session_id,
        user_id=actor_user_id,
    )

    return AgentQueryResponse(
        answer=final_answer or "Agent completed reasoning without final text.",
        workspace_id=request.workspace_id,
        session_id=request.session_id,
        steps=steps,
        plan=final_state.get("plan", []),
        alerts=alerts,
        has_critical_violation=has_crit,
    )


_SENSITIVE_KEY_MARKERS = (
    "authorization",
    "api_key",
    "apikey",
    "secret",
    "secret_value",
    "secret_ref",
    "token",
    "password",
    "passwd",
)


def _is_sensitive_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return any(marker in normalized for marker in _SENSITIVE_KEY_MARKERS)


def _redact(value: Any) -> Any:
    """Mask credential fields. The rest of the payload stays visible in the graph inspector."""
    if isinstance(value, dict):
        return {
            key: "***" if _is_sensitive_key(str(key)) else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def _coerce_tool_calls(message: AIMessage) -> list[dict[str, Any]]:
    """Read tool calls from the structured field or from an OpenAI-compatible payload."""
    calls: list[dict[str, Any]] = []
    for tool_call in getattr(message, "tool_calls", None) or []:
        if not isinstance(tool_call, dict):
            continue
        name = tool_call.get("name")
        if not name:
            continue
        args = tool_call.get("args") or {}
        calls.append({"name": name, "args": args if isinstance(args, dict) else {"value": args}})
    if calls:
        return calls

    raw_calls = (getattr(message, "additional_kwargs", None) or {}).get("tool_calls") or []
    for tool_call in raw_calls:
        if not isinstance(tool_call, dict):
            continue
        function = tool_call.get("function") if isinstance(tool_call.get("function"), dict) else {}
        name = function.get("name") or tool_call.get("name")
        if not name:
            continue
        args = function.get("arguments") if function else tool_call.get("args")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {"raw": args}
        if not isinstance(args, dict):
            args = {"value": args}
        calls.append({"name": name, "args": args})
    return calls


def _message_list(value: Any) -> list[Any]:
    if isinstance(value, (list, tuple)):
        return list(value)
    if value is None:
        return []
    return [value]


def _tool_result_from_message(message: Any) -> dict[str, Any]:
    if isinstance(message, dict):
        raw = message.get("content", "")
        name = message.get("name")
    else:
        raw = getattr(message, "content", "")
        name = getattr(message, "name", None)
    parsed: Any = raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = raw
    return {"tool_name": name, "output": _redact(parsed)}


def _tool_result_sse(
    tool_name: str | None,
    output: Any,
    alerts: list[dict[str, Any]],
    has_crit: bool,
) -> tuple[str, dict[str, Any]]:
    safe_output = _redact(output)
    payload = {
        "event": "tool_result",
        "tool_name": tool_name,
        "tool_output": safe_output,
        "alerts": alerts,
        "has_critical_violation": has_crit,
    }
    step = {
        "node_name": "tools",
        "step_type": "tool_result",
        "tool_name": tool_name,
        "tool_output": safe_output if isinstance(safe_output, dict) else {"raw": str(safe_output)},
        "alerts": alerts,
        "has_critical_violation": has_crit,
    }
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n", step


def generate_agent_events(
    graph: Any,
    initial_state: dict[str, Any],
    workspace_id: uuid.UUID,
    session_id: uuid.UUID | None = None,
    prompt: str = "",
    context_meta: dict[str, Any] | None = None,
    user_id: uuid.UUID | None = None,
) -> Generator[str, None, None]:
    """Yield Server-Sent Events (SSE) representing agent execution steps and persist observability logs."""
    prompt_str = prompt or (initial_state["messages"][-1].content if initial_state.get("messages") else "")
    yield f"data: {json.dumps({'event': 'start', 'prompt': prompt_str, 'workspace_id': str(workspace_id), 'session_id': str(session_id) if session_id else None}, ensure_ascii=False)}\n\n"

    meta = context_meta or {}
    context_payload = {
        "event": "context_loaded",
        "tools_count": meta.get("tools_count", 0),
        "tool_names": meta.get("tool_names", []),
        "memory_turns": meta.get("memory_turns", 0),
        "has_summary": meta.get("has_summary", False),
        "rules_count": meta.get("rules_count", 0),
    }
    yield f"data: {json.dumps(context_payload, ensure_ascii=False)}\n\n"

    start_time = time.perf_counter()
    collected_steps: list[dict[str, Any]] = []
    collected_alerts: list[dict[str, Any]] = []
    collected_rule_proposals: list[dict[str, Any]] = []
    has_critical_violation = False
    last_ai_content = ""
    last_tools_results: list[dict[str, Any]] = []
    last_plan_snapshot = ""

    try:
        for mode, chunk in graph.stream(
            initial_state,
            stream_mode=["updates", "custom"],
            config={"recursion_limit": 40},
        ):
            if mode == "custom":
                if isinstance(chunk, dict):
                    yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
                continue

            for node_name, node_update in chunk.items():
                if not isinstance(node_update, dict):
                    continue

                if "plan" in node_update and node_update["plan"]:
                    plan_items = node_update["plan"]
                    plan_snapshot = json.dumps(plan_items, sort_keys=True, ensure_ascii=False)
                    if plan_snapshot != last_plan_snapshot:
                        last_plan_snapshot = plan_snapshot
                        plan_event = {
                            "event": "plan_created",
                            "plan": plan_items,
                        }
                        yield f"data: {json.dumps(plan_event, ensure_ascii=False)}\n\n"

                if node_name == "agent":
                    messages = node_update.get("messages", [])
                    for msg in messages:
                        if isinstance(msg, AIMessage):
                            for tc in _coerce_tool_calls(msg):
                                safe_args = _redact(tc.get("args") or {})
                                payload = {
                                    "event": "tool_call",
                                    "tool": tc.get("name"),
                                    "args": safe_args,
                                }
                                collected_steps.append({
                                    "node_name": "agent",
                                    "step_type": "tool_call",
                                    "tool_name": tc.get("name"),
                                    "tool_args": safe_args,
                                })
                                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                            if msg.content:
                                last_ai_content = str(msg.content)
                                payload = {
                                    "event": "ai_message",
                                    "content": last_ai_content,
                                }
                                collected_steps.append({
                                    "node_name": "agent",
                                    "step_type": "ai_thought",
                                    "tool_output": last_ai_content,
                                })
                                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

                elif node_name == "synthesizer":
                    messages = node_update.get("messages", [])
                    for msg in messages:
                        if isinstance(msg, AIMessage) and msg.content:
                            last_ai_content = str(msg.content)
                            payload = {
                                "event": "ai_message",
                                "content": last_ai_content,
                            }
                            collected_steps.append({
                                "node_name": "synthesizer",
                                "step_type": "ai_thought",
                                "tool_output": last_ai_content,
                            })
                            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

                elif node_name == "tools":
                    # One result event per tool, as soon as that tool returns.
                    # Waiting for the guard dropped the data card whenever the
                    # guard update carried no messages.
                    last_tools_results = [
                        _tool_result_from_message(msg)
                        for msg in _message_list(node_update.get("messages"))
                    ]
                    for tr in last_tools_results:
                        if (
                            tr.get("tool_name") == "propose_monitoring_rule"
                            and isinstance(tr.get("output"), dict)
                            and isinstance(tr["output"].get("rule_proposal"), dict)
                        ):
                            prop = dict(tr["output"]["rule_proposal"])
                            # Auto-inherit endpoint args from earlier tool calls in this turn if LLM left monitor_parameters empty
                            if not prop.get("monitor_parameters"):
                                target_op = prop.get("endpoint_operation_key")
                                for st in reversed(collected_steps):
                                    if (
                                        st.get("step_type") == "tool_call"
                                        and st.get("tool_name") == target_op
                                        and isinstance(st.get("tool_args"), dict)
                                        and st["tool_args"]
                                    ):
                                        prop["monitor_parameters"] = dict(st["tool_args"])
                                        break
                            dedup_key = (
                                str(prop.get("endpoint_operation_key") or "").strip().lower(),
                                str(prop.get("source_path") or "").strip(),
                                str(prop.get("operator") or "").strip(),
                                json.dumps(prop.get("threshold"), sort_keys=True),
                                str(prop.get("severity") or "").strip().upper(),
                                int(prop.get("monitor_interval_seconds") or 30),
                                json.dumps(prop.get("monitor_parameters") or {}, sort_keys=True),
                            )
                            existing_keys = {
                                (
                                    str(p.get("endpoint_operation_key") or "").strip().lower(),
                                    str(p.get("source_path") or "").strip(),
                                    str(p.get("operator") or "").strip(),
                                    json.dumps(p.get("threshold"), sort_keys=True),
                                    str(p.get("severity") or "").strip().upper(),
                                    int(p.get("monitor_interval_seconds") or 30),
                                    json.dumps(p.get("monitor_parameters") or {}, sort_keys=True),
                                )
                                for p in collected_rule_proposals
                            }
                            if dedup_key not in existing_keys:
                                collected_rule_proposals.append(prop)
                    for t_res in last_tools_results:
                        sse, step = _tool_result_sse(
                            t_res.get("tool_name"),
                            t_res.get("output"),
                            [],
                            False,
                        )
                        collected_steps.append(step)
                        yield sse

                elif node_name == "process_and_guard":
                    alerts = node_update.get("alerts", [])
                    has_crit = node_update.get("has_critical_violation", False)
                    if has_crit:
                        has_critical_violation = True
                    if alerts:
                        collected_alerts.extend(alerts)
                    enriched_msgs = _message_list(node_update.get("messages"))

                    if not last_tools_results and enriched_msgs:
                        for em in enriched_msgs:
                            parsed_message = _tool_result_from_message(em)
                            sse, step = _tool_result_sse(
                                parsed_message.get("tool_name"),
                                parsed_message.get("output"),
                                alerts,
                                has_crit,
                            )
                            collected_steps.append(step)
                            yield sse
                    last_tools_results = []

                    guard_payload = {
                        "event": "guard_checked",
                        "alerts": alerts,
                        "has_critical_violation": has_crit,
                        "rules_evaluated": meta.get("rules_count", 0),
                    }
                    yield f"data: {json.dumps(guard_payload, ensure_ascii=False)}\n\n"

        # Guarantee any rule_proposal emitted by propose_monitoring_rule is attached
        # to the final response so the Human Approval Card always renders.
        if collected_rule_proposals and "```rule-proposal" not in last_ai_content:
            blocks = [
                f"```rule-proposal\n{json.dumps(p, ensure_ascii=False, indent=2)}\n```"
                for p in collected_rule_proposals
            ]
            last_ai_content = (
                (last_ai_content.strip() + "\n\n" + "\n\n".join(blocks)).strip()
                if last_ai_content.strip()
                else "\n\n".join(blocks)
            )
            yield f"data: {json.dumps({'event': 'ai_message', 'content': last_ai_content}, ensure_ascii=False)}\n\n"

        latency = (time.perf_counter() - start_time) * 1000.0
        save_agent_run_and_audit(
            workspace_id=workspace_id,
            prompt=prompt_str,
            steps_data=collected_steps,
            alerts_data=collected_alerts,
            has_critical=has_critical_violation,
            final_response=last_ai_content or "Execution completed.",
            latency_ms=latency,
            session_id=session_id,
            user_id=user_id,
        )

        yield f"data: {json.dumps({'event': 'completed', 'workspace_id': str(workspace_id), 'session_id': str(session_id) if session_id else None}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"
    except Exception as exc:
        latency = (time.perf_counter() - start_time) * 1000.0
        save_agent_run_and_audit(
            workspace_id=workspace_id,
            prompt=prompt_str,
            steps_data=collected_steps,
            alerts_data=collected_alerts,
            has_critical=True,
            final_response=None,
            latency_ms=latency,
            error_message=str(exc),
            session_id=session_id,
            user_id=user_id,
        )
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
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Stream LangGraph agent reasoning events as Server-Sent Events (SSE)."""
    ensure_workspace_access(session, current_user, request.workspace_id, allowed_roles=OPERATOR_ROLES)
    actor_user_id = current_user.id if isinstance(current_user, User) else None
    tools = load_workspace_tools(
        session=session,
        workspace_id=request.workspace_id,
        execution_service=execution_service,
    )

    ws = session.scalars(select(Workspace).where(Workspace.id == request.workspace_id)).first()
    clean_prompt, use_chart, use_rule = _resolve_prompt_capabilities(request)
    base_prompt = (ws.system_prompt.strip() if (ws and ws.system_prompt and ws.system_prompt.strip()) else DEFAULT_SYSTEM_PROMPT)
    if not tools:
        effective_system_prompt = NO_TOOLS_SYSTEM_PROMPT
    else:
        effective_system_prompt = base_prompt + CORE_AGENT_DIRECTIVES
        if use_chart:
            effective_system_prompt += CHART_OUTPUT_DIRECTIVE
        if use_rule:
            effective_system_prompt += RULE_PROPOSAL_DIRECTIVE
            tools = list(tools) + [build_propose_rule_tool([t.name for t in tools])]
    active_chat_model = (
        build_chat_model(ws.llm_config)
        if (ws and isinstance(getattr(ws, "llm_config", None), dict) and ws.llm_config)
        else chat_model
    )

    recent_messages, older_summary = ConversationMemoryService.get_session_history(
        session=session,
        workspace_id=request.workspace_id,
        session_id=request.session_id,
        max_recent_turns=5,
    )

    if older_summary:
        effective_system_prompt += f"\n\nContext summary of earlier messages in this conversation:\n{older_summary}"

    try:
        mappings_by_operation = FieldMappingRepository(session).list_active_by_workspace_grouped(
            request.workspace_id
        )
    except Exception:
        mappings_by_operation = {}

    graph = build_agent_graph(
        model=active_chat_model,
        tools=tools,
        system_prompt=effective_system_prompt,
        rules_by_metric=safety_rules,
        mappings_by_operation=mappings_by_operation,
        enable_llm_planner=True,
    )

    initial_state = {
        "messages": list(recent_messages) + [HumanMessage(content=clean_prompt)],
        "workspace_id": request.workspace_id,
    }

    context_meta = {
        "tools_count": len(tools),
        "tool_names": [t.name for t in tools],
        "memory_turns": len(recent_messages) // 2,
        "has_summary": bool(older_summary),
        "rules_count": sum(len(r) for r in safety_rules.values()),
    }

    def produce_events() -> Generator[str, None, None]:
        # Comment padding pushes proxies past their first-byte buffer so the
        # browser receives `start` before the graph blocks on the model.
        yield ":" + (" " * 2048) + "\n\n"
        yield from generate_agent_events(
            graph=graph,
            initial_state=initial_state,
            workspace_id=request.workspace_id,
            session_id=request.session_id,
            prompt=request.prompt,
            context_meta=context_meta,
            user_id=actor_user_id,
        )

    async def flush_each_event() -> AsyncIterator[str]:
        """Forward each SSE chunk as soon as the graph yields it."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        def produce() -> None:
            try:
                for chunk in produce_events():
                    loop.call_soon_threadsafe(queue.put_nowait, chunk)
            except Exception as exc:
                payload = json.dumps({"event": "error", "message": str(exc)})
                loop.call_soon_threadsafe(queue.put_nowait, f"data: {payload}\n\n")
                loop.call_soon_threadsafe(queue.put_nowait, "data: [DONE]\n\n")
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        worker = asyncio.create_task(asyncio.to_thread(produce))
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=5.0)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if item is None:
                    break
                yield item
                await asyncio.sleep(0)
        finally:
            await worker

    return StreamingResponse(
        flush_each_event(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _sse_chunk_to_ws_event(chunk: str) -> dict[str, Any] | None:
    """Convert an SSE data frame into a JSON-serializable dict for WebSocket transport."""
    for raw_line in chunk.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(":"):
            continue
        if line.startswith("data:"):
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                return {"event": "done"}
            try:
                parsed = json.loads(data_str)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                return None
    return None


@router.websocket("/ws/stream")
async def websocket_stream_agent_query(websocket: WebSocket) -> None:
    """Stream real-time LangGraph agent execution events over WebSocket (zero HTTP proxy buffering)."""
    await websocket.accept()
    try:
        raw_payload = await websocket.receive_json()
        request = AgentQueryRequest.model_validate(raw_payload)
    except WebSocketDisconnect:
        return
    except Exception as exc:
        try:
            await websocket.send_json({"event": "error", "message": f"Invalid request payload: {exc}"})
            await websocket.close(code=1008)
        except Exception:
            pass
        return

    execution_service = get_execution_service()
    chat_model = get_chat_model()
    ws_token = websocket.query_params.get("token") or (
        raw_payload.get("token") if isinstance(raw_payload, dict) else None
    )
    ws_user_id: uuid.UUID | None = None

    # Load workspace context in a short-lived DB session before starting the stream
    try:
        with session_scope() as session:
            ws_user = get_user_from_token(session, ws_token)
            if ws_user is None:
                await websocket.send_json({"event": "error", "message": "Authentication required."})
                await websocket.send_json({"event": "done"})
                await websocket.close(code=1008)
                return
            try:
                ensure_workspace_access(
                    session, ws_user, request.workspace_id, allowed_roles=OPERATOR_ROLES
                )
            except HTTPException as auth_exc:
                await websocket.send_json({"event": "error", "message": str(auth_exc.detail)})
                await websocket.send_json({"event": "done"})
                await websocket.close(code=1008)
                return
            ws_user_id = ws_user.id

            safety_rules = get_safety_rules(session)
            tools = load_workspace_tools(
                session=session,
                workspace_id=request.workspace_id,
                execution_service=execution_service,
            )
            ws = session.scalars(select(Workspace).where(Workspace.id == request.workspace_id)).first()
            clean_prompt, use_chart, use_rule = _resolve_prompt_capabilities(request)
            base_prompt = (
                ws.system_prompt.strip()
                if (ws and ws.system_prompt and ws.system_prompt.strip())
                else DEFAULT_SYSTEM_PROMPT
            )
            if not tools:
                effective_system_prompt = NO_TOOLS_SYSTEM_PROMPT
            else:
                effective_system_prompt = base_prompt + CORE_AGENT_DIRECTIVES
                if use_chart:
                    effective_system_prompt += CHART_OUTPUT_DIRECTIVE
                if use_rule:
                    effective_system_prompt += RULE_PROPOSAL_DIRECTIVE
                    tools = list(tools) + [build_propose_rule_tool([t.name for t in tools])]
            active_chat_model = (
                build_chat_model(ws.llm_config)
                if (ws and isinstance(getattr(ws, "llm_config", None), dict) and ws.llm_config)
                else chat_model
            )

            recent_messages, older_summary = ConversationMemoryService.get_session_history(
                session=session,
                workspace_id=request.workspace_id,
                session_id=request.session_id,
                max_recent_turns=5,
            )
            if older_summary:
                effective_system_prompt += (
                    f"\n\nContext summary of earlier messages in this conversation:\n{older_summary}"
                )

            try:
                mappings_by_operation = FieldMappingRepository(session).list_active_by_workspace_grouped(
                    request.workspace_id
                )
            except Exception:
                mappings_by_operation = {}
    except Exception as exc:
        try:
            await websocket.send_json({"event": "error", "message": f"Failed to load workspace context: {exc}"})
            await websocket.send_json({"event": "done"})
            await websocket.close()
        except Exception:
            pass
        return

    graph = build_agent_graph(
        model=active_chat_model,
        tools=tools,
        system_prompt=effective_system_prompt,
        rules_by_metric=safety_rules,
        mappings_by_operation=mappings_by_operation,
        enable_llm_planner=True,
    )

    initial_state = {
        "messages": list(recent_messages) + [HumanMessage(content=clean_prompt)],
        "workspace_id": request.workspace_id,
    }

    context_meta = {
        "tools_count": len(tools),
        "tool_names": [t.name for t in tools],
        "memory_turns": len(recent_messages) // 2,
        "has_summary": bool(older_summary),
        "rules_count": sum(len(r) for r in safety_rules.values()),
    }

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    stop_event = threading.Event()

    def produce() -> None:
        try:
            for chunk in generate_agent_events(
                graph=graph,
                initial_state=initial_state,
                workspace_id=request.workspace_id,
                session_id=request.session_id,
                prompt=request.prompt,
                context_meta=context_meta,
                user_id=ws_user_id,
            ):
                if stop_event.is_set():
                    break
                ev = _sse_chunk_to_ws_event(chunk)
                if ev is not None:
                    loop.call_soon_threadsafe(queue.put_nowait, ev)
        except Exception as exc:
            loop.call_soon_threadsafe(queue.put_nowait, {"event": "error", "message": str(exc)})
            loop.call_soon_threadsafe(queue.put_nowait, {"event": "done"})
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    worker = asyncio.create_task(asyncio.to_thread(produce))
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            await websocket.send_json(item)
            if item.get("event") == "done":
                break
    except WebSocketDisconnect:
        stop_event.set()
    except Exception:
        stop_event.set()
    finally:
        stop_event.set()
        try:
            await websocket.close()
        except Exception:
            pass
        # Let worker finish cleanly without blocking disconnect teardown
        if not worker.done():
            worker.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
