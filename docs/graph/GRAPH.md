# Graph Layer

## 1. Overview

The `graph` package compiles one LangGraph loop:

```text
START -> agent -> tools -> process_and_guard -> agent
                 \-> END
```

`agent` calls a chat model. If the reply contains tool calls, `tools` runs them and `process_and_guard` may attach safety alerts. The loop then returns to `agent`. A reply without tool calls ends the graph.

This is not a separate planner graph. `plan` is a list of the tool calls the model already emitted. `create_synthesizer_node` exists in `nodes.py` and is not added by `build_agent_graph`. The final answer is whatever the agent model returns after it has seen tool messages.

The package does not load workspaces, secrets, or rules. The caller passes the model, the tools, the optional system prompt, the optional rules, and the optional checkpointer.

## 2. Package structure

| Module | Responsibility |
|---|---|
| `state.py` | `AgentState` and the alert reducer. |
| `builder.py` | Wire the three compiled nodes and compile the graph. |
| `nodes.py` | Agent, tool wrapper, data guard, and the unused synthesizer factory. |
| `routing.py` | Decide `tools` or end, including the repeat and step caps. |
| `llm.py` | Build a `ChatOpenAI` client aimed at a local OpenAI-compatible server. |
| `config.py` | Build a LangGraph `thread_id` config. |
| `__init__.py` | Export `AgentState`, `build_agent_graph`, `get_local_chat_model`, and `make_thread_config`. |

`route_agent_output`, the node factories, and `create_synthesizer_node` are importable from their modules. They are not in `__all__`.

## 3. Tools and why they are used

| Tool | Where it appears | Why this layer uses it |
|---|---|---|
| LangGraph `StateGraph` | `build_agent_graph`. | The loop, conditional edges, and checkpointer hook are LangGraph's. This package does not implement its own scheduler. |
| `add_messages` | `AgentState.messages`. | A new message is appended. A returned `ToolMessage` with the same `id` replaces the earlier one, which is how the guard rewrites a payload. |
| `ToolNode` | `create_tools_node`. | Tool execution, argument binding, and tool-error messages stay in LangGraph. This wrapper only emits a start event and then calls `invoke`. |
| `ChatOpenAI` | `get_local_chat_model`. | LM Studio exposes an OpenAI-compatible HTTP API. The client is not an embedded model. |
| `RuleEvaluator` | `create_data_guard_node`. | Threshold checks stay in the processing package. The guard only finds a metric value and copies alerts onto the tool payload. |
| `get_stream_writer` | Every compiled node. | A stream can receive `node_started`. Outside a stream the call is ignored. |

## 4. State

`AgentState` is a `TypedDict` with `total=False`. Every field is optional.

| Field | Reducer | Who writes it |
|---|---|---|
| `messages` | `add_messages` | Agent appends the model reply. Tools append tool messages. The guard returns replacement tool messages. |
| `alerts` | `add_alerts`, which concatenates lists | The guard, only when at least one tool payload produced an alert. Old alerts are not removed. |
| `has_critical_violation` | Replace | The guard, only when it returns enriched messages. `True` when any alert in that return has `severity == "CRITICAL"`. A later quiet turn does not write `False`. |
| `plan` | Replace | The agent node. |
| `workspace_id` | Replace | No node in this package reads or writes it. Tools close over the workspace id they were built with. |
| `task_results` | Replace | No node writes it. |
| `current_task` | Replace | No node writes it. |

`add_alerts(None, None)` returns `[]`.

## 5. Compiled graph

`build_agent_graph(model, tools, system_prompt=None, rules_by_metric=None, checkpointer=None)`:

1. Adds node `agent` from `create_agent_node`.
2. Adds node `tools` from `create_tools_node`.
3. Adds node `process_and_guard` from `create_data_guard_node`. `None` rules become `{}`.
4. Connects `START` to `agent`.
5. Connects `agent` through `route_agent_output`. `"tools"` goes to `tools`. `END` ends.
6. Connects `tools` to `process_and_guard`, then `process_and_guard` back to `agent`.
7. Compiles with the given checkpointer. `None` means no memory between `invoke` calls.

The compiled graph does not contain a planner node or a synthesizer node.

Without a checkpointer, `make_thread_config` has no effect. With one, the caller passes that config as the LangGraph config. `make_thread_config` strips `thread_id` and rejects an empty string. A UUID is converted with `str`.

## 6. Agent node

The factory binds tools once with `model.bind_tools(tools)` when `tools` is non-empty. An empty tool list uses the model unchanged.

On each call:

1. Copy `messages` and `plan`.
2. Look backward until a `HumanMessage`. If a `ToolMessage` appears first, this pass is treated as synthesis. Otherwise it is treated as planning. That choice affects only the stream event.
3. Emit `node_started` with `node="agent"`, a 1-based `round`, and `stage` `synthesis` or `planning`.
4. If `system_prompt` is non-blank and `messages` is empty or does not already start with a `SystemMessage`, prepend one `SystemMessage` for this model call. The system message is not returned in state, so it is not stored. An existing leading `SystemMessage` is left as-is, even when its text differs from `system_prompt`.
5. If tools are mounted and this pass has no tool results yet, call `bind_tools(tools, tool_choice="required")`. A `TypeError` keeps the normal bound model. Any other exception from `invoke` on that required model is caught and the normal bound model is invoked once. If the required call used the same object as the normal model, the exception propagates.
6. Append one plan item per tool call: `id` continues from the current plan length, `tool` is the call name, `args` is the call args or `{}`, and `status` is `"executing"`.
7. If the reply has no tool calls and the plan is non-empty, replace the plan with the same items at `status="completed"`. Items are not marked failed. A later round that emits more tool calls does not change older items until a reply with no tool calls rewrites every item to `completed`.

`round` counts `AIMessage`s after the latest `HumanMessage`, plus one. The message being generated is not in state yet, so the first pass of a turn is round 1.

The node returns `{"messages": [response]}` and includes `plan` only when the updated list is non-empty.

## 7. Routing

`route_agent_output` returns `"tools"` or `END` (`"__end__"`).

| Condition | Result |
|---|---|
| No messages | End. |
| The last message is not an `AIMessage` with tool calls | End. |
| Any proposed call is treated as a repeated failure | End. The tool calls in that message are not run. |
| The number of `AIMessage`s that contain tool calls is at least 15, including the message just produced | End. Those calls are not run. |
| Otherwise | `"tools"`. |

`MAX_TOOL_CALL_STEPS` is 15. Because the current message is included, the 15th model reply that asks for tools ends the graph. Fourteen earlier tool rounds can run.

`is_repeated_failing_call` inspects `messages[:-1]`, so the current proposal is not counted as a prior attempt. For each proposed call it counts earlier `AIMessage` tool calls with the same `name` and the same `args`. It also sets a permanent-error flag when any `ToolMessage` with that tool `name` contains `premium`, `subscription`, or `unauthorized` after `lower`. The flag is not matched to arguments.

The call is repeated when that prior count is at least 2, or when the count is at least 1 and the permanent-error flag is set. The same name and arguments can therefore run twice. The third identical proposal ends the graph. One prior identical call plus a matching error word ends it on the next proposal. If any proposed call in the message trips this check, none of the calls are routed to tools.

A normal retry with different arguments, such as a corrected `limit`, is not this check. The word match is a substring of the whole tool content, so a successful payload that contains one of those words is also a permanent error.

The graph does not append an explanation when it ends on a cap. The last message remains the `AIMessage` that asked for tools.

## 8. Tools node

The node emits `node_started` with `node="tools"`, the tool-call count, and the tool names taken from the last message when that message is an `AIMessage`. It then returns `ToolNode(tools).invoke(state)`.

It does not update `plan`, evaluate rules, or choose a workspace. Tool exceptions are whatever `ToolNode` turns them into.

## 9. Data guard

`process_and_guard` emits `node_started` with `stage="guard"` and the number of metric keys in the rule map.

If `messages` is empty or the rule map is empty, it returns `{"messages": []}`. `add_messages` then adds nothing. `alerts` and `has_critical_violation` are left untouched.

Otherwise it walks backward from the end and stops at the first message that is not a `ToolMessage`. Only that trailing run of tool messages is considered. Older tool messages in the same state are not evaluated again.

For each of those messages:

1. Parse string content as JSON. A parse error skips the message. A dict content value is copied. Any other content is skipped.
2. For each metric key, take `payload[metric_key]` when that key is present. Otherwise, if `payload["data"]` is a dict and contains the key, use that. A top-level key whose value is `None` does not fall through to `data`.
3. Skip `None`. `0` and `False` are evaluated.
4. Call `RuleEvaluator.evaluate`. Nested paths and `FieldMappingService` are not used. Units are not converted.
5. If that message produced at least one alert, write `safety_guard` onto the payload. When `data` is a dict, write the same object there too. `safety_guard` is `has_violation=True`, the alert list, and `summary` `SAFETY ALERT: {n} threshold violation(s) detected.`
6. Replace that tool message with a new `ToolMessage` that keeps `tool_call_id`, `id`, and `name`, and whose content is the JSON payload with `ensure_ascii=False`.

Messages with no alerts are not returned, so their original content stays. The replacements are reversed back into chronological order before the return.

The return also sets `alerts` to every alert from this pass and `has_critical_violation` to whether any of them has severity `CRITICAL`. Severity is a string compare. There is no other critical check.

A tool JSON list, or a metric nested under another object, produces no alert from this node.

## 10. Synthesizer factory

`create_synthesizer_node(model, system_prompt=None)` builds a node that is not compiled into the graph. Its `system_prompt` argument is unused.

The node would invoke the model with a fixed synthesis instruction plus the current messages, then mark every plan item `completed`. `build_agent_graph` does not add this node. After tools, control returns to `agent`, which uses the caller's system prompt and the same model binding.

## 11. Local model

`get_local_chat_model(base_url=None, model_name=None, temperature=0.0)` returns `ChatOpenAI`.

| Setting | Resolution |
|---|---|
| Base URL | Argument, else `LOCAL_LLM_BASE_URL`, else `http://127.0.0.1:1234/v1`. |
| Model | Argument, else `LOCAL_LLM_MODEL`, else `qwen2.5-coder-7b-instruct`. |
| API key | The literal `"lm-studio"`. It is not read from the environment. |
| Temperature | The argument. The default is `0.0`. |

The function does not open a connection. The first `invoke` does.

## 12. Stream events

Each compiled node calls `get_stream_writer`. Any exception, including "no stream is active", is ignored and the node continues.

| Node | `event` | Extra fields |
|---|---|---|
| `agent` | `node_started` | `round`, `stage` `planning` or `synthesis`, `title`, `detail` |
| `tools` | `node_started` | `stage="tools"`, `title`, `tools` |
| `process_and_guard` | `node_started` | `stage="guard"`, `title`, `detail` |

Tool payloads such as `tool_executing` are emitted by the application tool wrapper, not by this package.

## 13. Boundaries

This package does not:

- build tools or execute HTTP;
- read `MetricDefinition` rows or call `parse_rules_from_metric`;
- map `source_path` or convert units;
- persist `agent_runs`, steps, or audit events;
- clear `alerts` or set `has_critical_violation` back to `False`;
- explain a loop cap in a new message;
- compile `create_synthesizer_node`;
- write `task_results`, `current_task`, or `workspace_id`.

The API route is what loads tools, parses rules, builds the model, and invokes the compiled graph.

## 14. Testing status

Graph unit tests use an in-memory scripted chat model. They do not call LM Studio.

| Module | What it currently asserts |
|---|---|
| `test_agent_graph.py` | One tool call then a final answer. No tools ends after the first reply. `MemorySaver` keeps one thread's messages and isolates a second thread. A blank `thread_id` raises `ValueError`. A validation error followed by different arguments runs the tool twice and then answers. |
| `test_data_guard_graph.py` | A critical payload gains `safety_guard`, two alerts, `has_critical_violation=True`, and the next model call sees `SAFETY ALERT`. A value under the threshold leaves the tool JSON without `safety_guard`. |
| `test_plan_and_solve_graph.py` | Two tool calls in one model reply become two plan items, and the following answer marks both `completed`. |

`TESTING.md` lists the command and the branches these tests do not cover. Live scripts that call `get_local_chat_model` are not part of that command.
