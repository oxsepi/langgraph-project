# Graph Test Strategy

`GRAPH.md` describes the compiled loop. This file describes which tests exercise it and which command to run.

## Isolation rules

Graph unit tests must not require LM Studio, PostgreSQL, or a live API.

They use a scripted `BaseChatModel` whose `bind_tools` records tools and ignores `tool_choice`. A test that calls `get_local_chat_model` against `127.0.0.1:1234` is a live model test and is not part of this command.

Tool implementations in these tests are either a local `@tool` or `create_tool_from_endpoint` with a mock `APIExecutionService`.

## Unit modules

Run these from the repository root:

```powershell
uv run pytest src/langgraph_project/tests/test_agent_graph.py src/langgraph_project/tests/test_data_guard_graph.py src/langgraph_project/tests/test_plan_and_solve_graph.py -v
```

| Module | What it currently asserts |
|---|---|
| `src/langgraph_project/tests/test_agent_graph.py` | A scripted tool call runs the endpoint tool once and the next scripted reply becomes the final message. An empty tool list ends after one assistant message. `MemorySaver` restores the first turn on the same `thread_id` and does not show that turn to a second thread. `make_thread_config("   ")` raises `ValueError`. A first call with `limit=500` returns `PARAMETER_VALIDATION_ERROR`, and a second call with `limit=100` returns success. |
| `src/langgraph_project/tests/test_data_guard_graph.py` | Pressure `4850` against warning and critical rules adds `safety_guard` with both severities, sets `has_critical_violation`, appends two alerts, and shows `SAFETY ALERT` to the next model call. Pressure `3200` does not add `safety_guard`. |
| `src/langgraph_project/tests/test_plan_and_solve_graph.py` | One assistant message with two tool calls records two plan items. The following answer marks both `completed` and is the last message. |

`test_dynamic_workspace_agent.py`, `test_multi_source_agent_graph.py`, and the API stream tests also call `build_agent_graph`. They are not part of the command above. `test_live_llm_api.py` and `test_local_lmstudio.py` are live scripts.

The scripted `bind_tools` returns `self` and drops `tool_choice`. These tests do not prove that `tool_choice="required"` was sent to a provider.

## Behaviors these modules do not cover

The implementation includes the following. The unit command above does not yet assert them:

- The third identical name and argument list ending at `route_agent_output` before `ToolNode`.
- A tool body containing `premium`, `subscription`, or `unauthorized` blocking the next identical call.
- The 15th AI message that contains tool calls ending the graph without execution.
- `tool_choice="required"`, the `TypeError` fallback, and the second invoke after another exception.
- A leading `SystemMessage` suppressing the configured system prompt, and the prompt not being stored in state.
- `has_critical_violation` remaining `True` on a later turn that produces no alerts.
- A top-level `None` hiding a numeric value under `data`.
- A non-dict JSON tool body, and a metric nested below `data`.
- `create_synthesizer_node` staying out of the compiled graph, and its unused `system_prompt` argument.
- `task_results` and `current_task` remaining unset.
- `get_local_chat_model` default URL, model name, and literal API key.

Add those cases with the scripted model or a direct call to `route_agent_output` before describing them as covered.
