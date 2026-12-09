from __future__ import annotations

import json
import re
from typing import Any, Callable, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.config import get_stream_writer
from langgraph.prebuilt import ToolNode

from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.graph.state import AgentState
from langgraph_project.processing.guard_pipeline import DataGuardPipeline
from langgraph_project.processing.rule_engine import RuleDefinition


def _emit_stream_event(payload: dict[str, Any]) -> None:
    """Safely emit a custom LangGraph streaming event if running inside a stream context."""
    try:
        writer = get_stream_writer()
        writer(payload)
    except Exception:
        pass


def _drop_dangling_tool_call_messages(messages: list[Any]) -> list[Any]:
    """Remove any AIMessage with tool_calls not followed by a ToolMessage (prevents OpenAI/LM Studio 400)."""
    cleaned: list[Any] = []
    for idx, msg in enumerate(messages):
        if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
            next_msg = messages[idx + 1] if idx + 1 < len(messages) else None
            if not isinstance(next_msg, ToolMessage):
                continue
        cleaned.append(msg)
    return cleaned


def _current_turn_round(messages: list[Any]) -> int:
    """Count agent reasoning rounds since the latest HumanMessage."""
    rounds = 1
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            break
        if isinstance(msg, AIMessage):
            rounds += 1
    return rounds


_NUMBERED_ITEM_RE = re.compile(r"^\s*(?:[0-9]+|[۰-۹]+)\s*[-.):\]]\s*(.+?)\s*$")
_BULLET_ITEM_RE = re.compile(r"^\s*[-*•]\s+(.+?)\s*$")
_MULTI_PART_CUE_RE = re.compile(
    r"(,|\band\b|\bcompare\b|\bboth\b|\bvs\.?\b|\bversus\b|،| و |مقایسه|هر دو)",
    re.IGNORECASE,
)


def decompose_prompt_tasks(prompt: str) -> list[str]:
    """Deterministically split an explicitly multi-part prompt into individual sub-tasks."""
    text = (prompt or "").strip()
    if not text:
        return []

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) >= 2:
        numbered = [_NUMBERED_ITEM_RE.match(line) for line in lines]
        if all(numbered):
            return [m.group(1).strip() for m in numbered if m and m.group(1).strip()]

        bullets = [_BULLET_ITEM_RE.match(line) for line in lines]
        if all(bullets):
            return [m.group(1).strip() for m in bullets if m and m.group(1).strip()]

    # Multiple explicit questions separated by '?' or '؟'
    questions = [q.strip() for q in re.split(r"(?<=[?؟])\s+", text) if q.strip()]
    if len(questions) >= 2 and all(q.endswith(("?", "؟")) and len(q) >= 4 for q in questions):
        return questions

    return [text]


def _extract_json_string_list(raw_text: str) -> list[str]:
    """Parse a JSON array of non-empty strings from an LLM response (tolerate code fences)."""
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return []
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []
    items = [str(item).strip() for item in parsed if isinstance(item, str) and str(item).strip()]
    return items[:8]


def create_planner_node(
    model: BaseChatModel,
    tools: list[BaseTool],
    *,
    enable_llm_planner: bool = False,
) -> Callable[[AgentState], dict[str, Any]]:
    """Decompose multi-part prompts into an explicit task plan before agent execution."""

    def planner_node(state: AgentState) -> dict[str, Any]:
        messages = list(state.get("messages", []))
        latest_prompt = ""
        for msg in reversed(messages):
            if isinstance(msg, HumanMessage):
                latest_prompt = str(msg.content or "").strip()
                break

        if not latest_prompt or not tools:
            return {"plan": [], "current_task": None, "current_task_msg_index": len(messages)}

        tasks = decompose_prompt_tasks(latest_prompt)

        if len(tasks) <= 1 and enable_llm_planner and _MULTI_PART_CUE_RE.search(latest_prompt):
            _emit_stream_event({
                "event": "node_started",
                "node": "planner",
                "stage": "planning",
                "title": "Mission Planner",
                "detail": "Analyzing prompt for multi-task decomposition...",
            })
            planner_prompt = (
                "You are a task decomposition planner. "
                "Break the user's request into independent, concrete sub-tasks ONLY if it asks for multiple distinct items, "
                "entities, API queries, or multiple distinct alert rules (e.g. two different thresholds or assets). "
                "NEVER split a single monitoring rule's polling schedule and threshold condition into separate sub-tasks "
                "(e.g. 'check BTC every 5 minutes and alert if it crosses 50500' is ONE single task, not two). "
                "NEVER create a separate sub-task for formatting, summarizing, or chart/visualization instructions "
                "(such as 'show a bar chart', 'plot a graph', or 'format as a table') — those are handled automatically in the final synthesis. "
                "Return ONLY a JSON array of short strings (e.g. [\"Task 1\", \"Task 2\"]). "
                "If the request only needs one task, return a 1-element JSON array."
            )
            try:
                resp = model.invoke([
                    SystemMessage(content=planner_prompt),
                    HumanMessage(content=latest_prompt),
                ])
                llm_tasks = _extract_json_string_list(str(getattr(resp, "content", "") or ""))
                if len(llm_tasks) >= 2:
                    tasks = llm_tasks
            except Exception:
                pass

        if len(tasks) < 2:
            return {"plan": [], "current_task": None, "current_task_msg_index": len(messages)}

        _emit_stream_event({
            "event": "node_started",
            "node": "planner",
            "stage": "planning",
            "title": "Mission Planner",
            "detail": f"Decomposed prompt into {len(tasks)} sequential sub-tasks.",
        })

        plan_items: list[dict[str, Any]] = [
            {
                "id": idx,
                "description": task_text,
                "tool": "",
                "status": "executing" if idx == 1 else "pending",
            }
            for idx, task_text in enumerate(tasks, start=1)
        ]

        return {
            "plan": plan_items,
            "current_task": tasks[0],
            "current_task_msg_index": len(messages),
            "task_results": [],
        }

    return planner_node


def create_advance_plan_node() -> Callable[[AgentState], dict[str, Any]]:
    """Mark the current sub-task completed and advance to the next pending sub-task."""

    def advance_plan_node(state: AgentState) -> dict[str, Any]:
        messages = list(state.get("messages", []))
        plan = [dict(item) for item in (state.get("plan") or [])]

        next_task_desc: str | None = None
        for item in plan:
            if item.get("status") == "executing":
                item["status"] = "completed"
                break

        for item in plan:
            if item.get("status") == "pending":
                item["status"] = "executing"
                next_task_desc = str(item.get("description") or "")
                break

        return {
            "plan": plan,
            "current_task": next_task_desc,
            "current_task_msg_index": len(messages),
        }

    return advance_plan_node


def create_agent_node(
    model: BaseChatModel,
    tools: list[BaseTool],
    system_prompt: str | None = None,
) -> Callable[[AgentState], dict[str, Any]]:
    model_with_tools = model.bind_tools(tools) if tools else model

    def agent_node(state: AgentState) -> dict[str, Any]:
        messages = list(state.get("messages", []))
        plan = [dict(item) for item in (state.get("plan") or [])]
        current_task = state.get("current_task")
        task_msg_idx = state.get("current_task_msg_index", 0)

        # Determine whether this pass occurs after tool results in the current task/turn
        has_tool_results = False
        if current_task:
            for m in messages[task_msg_idx:]:
                if isinstance(m, ToolMessage):
                    has_tool_results = True
                    break
        else:
            for m in reversed(messages):
                if isinstance(m, HumanMessage):
                    break
                if isinstance(m, ToolMessage):
                    has_tool_results = True
                    break

        round_num = _current_turn_round(messages)
        task_label = ""
        if current_task and plan:
            active_idx = next(
                (i + 1 for i, item in enumerate(plan) if item.get("status") == "executing"),
                None,
            )
            if active_idx is not None:
                task_label = f" (Task {active_idx}/{len(plan)})"

        _emit_stream_event({
            "event": "node_started",
            "node": "agent",
            "round": round_num,
            "stage": "synthesis" if has_tool_results else "planning",
            "title": (
                f"Agent Synthesis{task_label or f' (Round {round_num})'}"
                if has_tool_results
                else f"Agent Reasoning{task_label or f' (Round {round_num})'}"
            ),
            "detail": (
                f"Reviewing tool output for: {current_task}"
                if (has_tool_results and current_task)
                else (
                    f"Executing sub-task: {current_task}"
                    if current_task
                    else (
                        "Analyzing tool outputs and synthesizing response..."
                        if has_tool_results
                        else f"Evaluating prompt against {len(tools)} mounted tool(s)..."
                    )
                )
            ),
        })

        effective_system = system_prompt.strip() if (system_prompt and system_prompt.strip()) else ""
        if current_task:
            # Surface compact results from earlier sub-tasks in the SAME turn so dependent
            # sub-tasks (e.g. coordinates -> weather) reuse them instead of re-calling the same tool.
            last_human_idx = 0
            for i in range(len(messages) - 1, -1, -1):
                if isinstance(messages[i], HumanMessage):
                    last_human_idx = i
                    break
            prior_snippets: list[str] = []
            for m in messages[last_human_idx:task_msg_idx]:
                if isinstance(m, ToolMessage):
                    t_name = getattr(m, "name", None) or "tool"
                    raw = str(m.content or "").strip()
                    if raw:
                        prior_snippets.append(f"- {t_name}: {raw[:400]}")
            prior_context_block = (
                "\nPRIOR SUB-TASK RESULTS IN THIS TURN (reuse these values; do NOT re-call tools already executed above):\n"
                + "\n".join(prior_snippets)
                if prior_snippets
                else ""
            )

            task_directive = (
                f"ACTIVE PLAN-AND-SOLVE SUB-TASK{task_label}: {current_task}\n"
                "Focus ONLY on completing this specific sub-task right now. "
                "Do NOT invoke any tool unrelated to this sub-task."
                + prior_context_block
                + "\n"
                + (
                    "You have received tool output for this sub-task. If another tool is needed for THIS sub-task, call it; "
                    "otherwise reply briefly with the observed result so the planner can advance to the next sub-task."
                    if has_tool_results
                    else "Call ONLY the required tool(s) for THIS sub-task now. Do not answer from old conversation memory."
                )
            )
            effective_system = f"{effective_system}\n\n{task_directive}".strip()

        if current_task:
            # Lean sub-task context: pass only the active sub-task and its own tool messages
            # so local LLMs stay fast and never get distracted by earlier sub-tasks or old chat memory.
            subtask_messages = _drop_dangling_tool_call_messages(messages[task_msg_idx:])
            # Avoid duplicating if subtask_messages already starts with this exact HumanMessage
            if (
                subtask_messages
                and isinstance(subtask_messages[0], HumanMessage)
                and str(subtask_messages[0].content or "").strip() == str(current_task).strip()
            ):
                model_messages = subtask_messages
            else:
                model_messages = [HumanMessage(content=str(current_task))] + subtask_messages
            if effective_system:
                model_messages = [SystemMessage(content=effective_system)] + model_messages
        else:
            model_messages = _drop_dangling_tool_call_messages(messages)
            if effective_system:
                if model_messages and isinstance(model_messages[0], SystemMessage):
                    model_messages = [SystemMessage(content=effective_system)] + model_messages[1:]
                else:
                    model_messages = [SystemMessage(content=effective_system)] + model_messages

        # The first pass of a turn (or of a new sub-task) must call a tool when tools are mounted.
        # Otherwise the model answers from memory and the graph never records
        # a tool call or a returned payload.
        active_model = model_with_tools
        if tools and not has_tool_results:
            try:
                active_model = model.bind_tools(tools, tool_choice="required")
            except TypeError:
                active_model = model_with_tools

        try:
            response = active_model.invoke(model_messages)
        except Exception:
            if active_model is model_with_tools:
                raise
            response = model_with_tools.invoke(model_messages)

        tool_calls = getattr(response, "tool_calls", None) or []
        updated_plan = list(plan)
        if current_task and updated_plan:
            # In Plan-and-Solve mode, attach tool metadata to the active executing task
            if tool_calls:
                for item in updated_plan:
                    if item.get("status") == "executing":
                        item["tool"] = tool_calls[0].get("name") or item.get("tool", "")
                        item["args"] = tool_calls[0].get("args") or item.get("args") or {}
                        break
        elif tool_calls:
            for idx, tc in enumerate(tool_calls, start=len(updated_plan) + 1):
                updated_plan.append({
                    "id": idx,
                    "tool": tc.get("name"),
                    "args": tc.get("args") or {},
                    "status": "executing",
                })
        elif not tool_calls and updated_plan:
            updated_plan = [{**item, "status": "completed"} for item in updated_plan]

        result: dict[str, Any] = {"messages": [response]}
        if updated_plan:
            result["plan"] = updated_plan
        return result

    return agent_node


def create_tools_node(tools: list[BaseTool]) -> Callable[[AgentState], dict[str, Any]]:
    """Wrap LangGraph ToolNode to emit live start notifications before executing tools."""
    tool_node = ToolNode(tools)

    def tools_node(state: AgentState) -> dict[str, Any]:
        messages = state.get("messages", [])
        tool_calls: list[dict[str, Any]] = []
        if messages and isinstance(messages[-1], AIMessage):
            tool_calls = getattr(messages[-1], "tool_calls", None) or []

        _emit_stream_event({
            "event": "node_started",
            "node": "tools",
            "stage": "tools",
            "title": f"Executing {len(tool_calls)} Tool(s)",
            "tools": [tc.get("name") for tc in tool_calls],
        })
        return tool_node.invoke(state)

    return tools_node


def create_synthesizer_node(
    model: BaseChatModel,
    system_prompt: str | None = None,
) -> Callable[[AgentState], dict[str, Any]]:
    """Node that consolidates all executed tool outputs into a comprehensive, multi-item synthesized response."""

    def synthesizer_node(state: AgentState) -> dict[str, Any]:
        _emit_stream_event({
            "event": "node_started",
            "node": "synthesizer",
            "stage": "synthesis",
            "title": "Response Synthesizer",
            "detail": "Consolidating collected tool outputs into a final response...",
        })

        messages = list(state.get("messages", []))
        plan = state.get("plan", [])

        messages = _drop_dangling_tool_call_messages(messages)

        # Scope synthesis strictly to the current user turn so older conversation
        # memory never leaks unrelated items into the current turn's response.
        last_human_idx = -1
        for i in range(len(messages) - 1, -1, -1):
            if isinstance(messages[i], HumanMessage):
                last_human_idx = i
                break
        current_turn_messages = messages[last_human_idx:] if last_human_idx >= 0 else messages

        synthesis_directive = (
            "You are an operational intelligence synthesizer. "
            "All required tool invocations and telemetry for this mission have finished executing.\n\n"
            "SYNTHESIS GUIDELINES:\n"
            "1. Current-Turn Coverage: Answer ONLY the user's latest request using the tool results from this turn. "
            "Do NOT repeat or summarize unrelated data from earlier conversation turns.\n"
            "2. Multi-Item Coverage: If the user requested multiple items in this turn, explicitly report every one.\n"
            "3. Structured Presentation: Format your response clearly using bullet points, bold key values, or markdown tables.\n"
            "4. Factuality: Accurately report observed values from the tool results. If any tool returned a restriction or error, explain it clearly.\n"
            "5. Safety Violations: If any safety alerts or critical violations are present, highlight them prominently.\n"
            "6. No Unsolicited Charts: Do NOT output a ```chart-spec block unless explicitly instructed in the system directives above."
        )
        if system_prompt and system_prompt.strip():
            full_directive = f"{system_prompt.strip()}\n\n{synthesis_directive}"
        else:
            full_directive = synthesis_directive

        synthesis_messages = [SystemMessage(content=full_directive)] + current_turn_messages

        # Ensure the conversation ends on a user turn so OpenAI-compatible local models
        # (such as Qwen in LM Studio) do not return an empty completion after an assistant turn.
        if synthesis_messages and isinstance(synthesis_messages[-1], AIMessage):
            synthesis_messages.append(
                HumanMessage(
                    content=(
                        "Provide the final consolidated response for the user's latest request above."
                    )
                )
            )

        response = model.invoke(synthesis_messages)

        # Deterministically append any rule_proposal returned by propose_monitoring_rule
        # in this turn so the Human-in-the-Loop approval card always renders reliably.
        prior_tool_args_by_name: dict[str, dict[str, Any]] = {}
        for m in current_turn_messages:
            if isinstance(m, AIMessage) and getattr(m, "tool_calls", None):
                for tc in m.tool_calls:
                    t_name = tc.get("name")
                    t_args = tc.get("args")
                    if t_name and t_name != "propose_monitoring_rule" and isinstance(t_args, dict) and t_args:
                        prior_tool_args_by_name[str(t_name)] = dict(t_args)

        proposals: list[dict[str, Any]] = []
        seen_proposal_keys: set[tuple[Any, ...]] = set()
        for m in current_turn_messages:
            if isinstance(m, ToolMessage) and getattr(m, "name", None) == "propose_monitoring_rule":
                try:
                    parsed = json.loads(m.content) if isinstance(m.content, str) else m.content
                    if isinstance(parsed, dict) and isinstance(parsed.get("rule_proposal"), dict):
                        prop = dict(parsed["rule_proposal"])
                        if not prop.get("monitor_parameters"):
                            op_key = str(prop.get("endpoint_operation_key") or "")
                            if op_key in prior_tool_args_by_name:
                                prop["monitor_parameters"] = dict(prior_tool_args_by_name[op_key])
                        dedup_key = (
                            str(prop.get("endpoint_operation_key") or "").strip().lower(),
                            str(prop.get("source_path") or "").strip(),
                            str(prop.get("operator") or "").strip(),
                            json.dumps(prop.get("threshold"), sort_keys=True),
                            str(prop.get("severity") or "").strip().upper(),
                            int(prop.get("monitor_interval_seconds") or 30),
                            json.dumps(prop.get("monitor_parameters") or {}, sort_keys=True),
                        )
                        if dedup_key not in seen_proposal_keys:
                            seen_proposal_keys.add(dedup_key)
                            proposals.append(prop)
                except Exception:
                    pass

        if proposals:
            text = str(getattr(response, "content", "") or "")
            if "```rule-proposal" not in text:
                blocks = [
                    f"```rule-proposal\n{json.dumps(p, ensure_ascii=False, indent=2)}\n```"
                    for p in proposals
                ]
                merged = (text.strip() + "\n\n" + "\n\n".join(blocks)).strip()
                response = AIMessage(content=merged)

        updated_plan = [
            {**item, "status": "completed"}
            for item in plan
        ] if plan else []

        result: dict[str, Any] = {"messages": [response]}
        if updated_plan:
            result["plan"] = updated_plan
        return result

    return synthesizer_node


def create_data_guard_node(
    rules_by_metric: dict[str, Sequence[RuleDefinition]] | None = None,
    mappings_by_operation: dict[str, Sequence[tuple[APIFieldMapping, MetricDefinition]]] | None = None,
) -> Callable[[AgentState], dict[str, Any]]:
    """Node that intercepts ToolMessages, runs field mapping + unit conversion + rules, and enriches payloads."""
    rules = rules_by_metric or {}
    mappings = mappings_by_operation or {}

    def data_guard_node(state: AgentState) -> dict[str, Any]:
        total_configured = len(rules) + sum(len(v) for v in mappings.values())
        _emit_stream_event({
            "event": "node_started",
            "node": "process_and_guard",
            "stage": "guard",
            "title": "Safety & Data Guard",
            "detail": f"Evaluating outputs against {total_configured} rule/mapping group(s)...",
        })
        messages = state.get("messages", [])
        if not messages or (not rules and not mappings):
            return {"messages": []}

        enriched_tool_messages = []
        all_triggered_alerts: list[dict[str, Any]] = []

        # Find trailing ToolMessages
        for msg in reversed(messages):
            if not isinstance(msg, ToolMessage):
                break

            raw_content = msg.content
            payload = None
            if isinstance(raw_content, str):
                try:
                    payload = json.loads(raw_content)
                except Exception:
                    payload = None
            elif isinstance(raw_content, dict):
                payload = dict(raw_content)

            if isinstance(payload, dict):
                guard_out = DataGuardPipeline.evaluate_payload(
                    payload,
                    tool_name=getattr(msg, "name", None),
                    rules_by_metric=rules,
                    mappings_by_operation=mappings,
                )

                if guard_out.alerts:
                    all_triggered_alerts.extend(guard_out.alerts)
                    safety_info = {
                        "has_violation": True,
                        "alerts": guard_out.alerts,
                        "mapped_metrics": guard_out.mapped_metrics,
                        "summary": f"SAFETY ALERT: {len(guard_out.alerts)} threshold violation(s) detected.",
                    }
                    payload["safety_guard"] = safety_info
                    if isinstance(payload.get("data"), dict):
                        payload["data"]["safety_guard"] = safety_info

                    enriched_tool_messages.append(
                        ToolMessage(
                            content=json.dumps(payload, ensure_ascii=False),
                            tool_call_id=msg.tool_call_id,
                            id=msg.id,
                            name=getattr(msg, "name", None),
                        )
                    )

        if enriched_tool_messages:
            enriched_tool_messages.reverse()
            has_crit = any(a["severity"] == "CRITICAL" for a in all_triggered_alerts)
            return {
                "messages": enriched_tool_messages,
                "alerts": all_triggered_alerts,
                "has_critical_violation": has_crit,
            }

        return {"messages": []}

    return data_guard_node