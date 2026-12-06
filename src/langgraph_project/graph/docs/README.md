# Graph Layer

`GRAPH.md` in this folder is the behavioral reference. This file is the short map. `ARCHITECTURE.md` records the design choices, and `TESTING.md` records how the layer is tested.

## Purpose

The graph package compiles a tool-calling loop. The agent model either requests tools or ends the turn. Tool results pass through a data guard and then return to the agent.

The caller supplies the model, the tools, the system prompt, the rules, and any checkpointer. This package does not load a workspace.

## Layout

| Module | Responsibility |
|---|---|
| `builder.py` | `build_agent_graph`. |
| `nodes.py` | Agent, tools, and `process_and_guard`. |
| `routing.py` | End the loop, or run tools, with a repeat check and a 15-message cap. |
| `state.py` | Messages, alerts, plan, and unused task fields. |
| `llm.py` | Local OpenAI-compatible chat client. |
| `config.py` | `thread_id` config for a checkpointer. |

## Compiled loop

```text
START -> agent -> tools -> process_and_guard -> agent
                 \-> END
```

```python
from langgraph_project.graph import build_agent_graph, get_local_chat_model

graph = build_agent_graph(
    get_local_chat_model(),
    tools,
    system_prompt=prompt,
    rules_by_metric=rules,
)
state = graph.invoke({"messages": [human_message]})
```

`get_local_chat_model` uses `LOCAL_LLM_BASE_URL` or `http://127.0.0.1:1234/v1`, and `LOCAL_LLM_MODEL` or `qwen2.5-coder-7b-instruct`. The API key sent to that server is the literal `lm-studio`.

Pass a checkpointer to keep messages across `invoke` calls, and pass `make_thread_config(thread_id)` as the run config. Without a checkpointer the thread config does nothing.

## Behavior that is easy to miss

- The first pass of a turn, before any tool result, asks the model for `tool_choice="required"` when the model accepts that argument.
- The same tool name and arguments can run twice. The third identical proposal ends the graph without running it. A prior tool message containing `premium`, `subscription`, or `unauthorized` ends the next identical proposal.
- The 15th model reply that contains tool calls is not executed.
- The guard looks up each metric key on the tool JSON object, then on `data`. It does not use field paths. Alerts accumulate. `has_critical_violation` is not cleared on a later quiet turn.
- `plan` records tool calls. It is not a separate planner. `create_synthesizer_node` is not part of the compiled graph.
