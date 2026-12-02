# Graph Architecture Decision Record

## Status

This record describes the graph package as it is compiled today. `GRAPH.md` is the behavioral reference. This document does not specify workspace loading, tool construction, or run persistence.

## Context

The agent has to choose a tool, observe the result, and answer. Some tool payloads carry numbers that already have declarative threshold rules. A model can also repeat a failing call or keep requesting tools.

The project already has a connector, an execution service, and a rule evaluator. The graph should arrange those results. It should not query PostgreSQL or own HTTP.

## Decision

`build_agent_graph` compiles three nodes: `agent`, `tools`, and `process_and_guard`.

`agent` is both the step that requests tools and the step that writes the final answer. The distinction is only whether a `ToolMessage` already exists since the latest human message. The first of those passes prefers `tool_choice="required"` so a mounted tool is actually invoked.

`tools` is LangGraph's `ToolNode` plus a stream event. `process_and_guard` evaluates rules against the trailing tool messages and replaces a message only when an alert fired. The same message id lets `add_messages` overwrite the payload the model will see.

Routing ends the graph when the model does not ask for tools, when a proposed call repeats a prior identical call too often, or when 15 AI messages have already asked for tools. A checkpointer is optional and is not created here.

`plan` is a derived log of those tool calls. `create_synthesizer_node` is not compiled. `task_results` and `current_task` are unused state fields.

## Rationale

- One agent node keeps the final answer on the same model and system prompt as the tool decision. A second synthesizer would be a second prompt that this builder does not install.
- Forcing a tool on the first pass avoids an answer that never records a tool payload. Models that reject `tool_choice` fall back to a normal tool binding. A failed required invoke is retried once without the requirement.
- The guard runs before the model sees the tool message, and it rewrites that message in place. The model can mention `safety_guard` without a separate channel.
- Rules are passed in as `RuleDefinition`s. The graph does not parse metric metadata and does not map provider paths. A value is found only as a top-level key or a key inside `data`.
- Alerts append. The critical flag is written only when this pass produced alerts. A checkpointer can therefore keep an old `True`. The node does not treat "no alert" as an explicit clear.
- The repeat check allows one retry of the same arguments and blocks the third. A permanent-error word blocks the second. Different arguments remain a normal retry. Ending the graph leaves the unanswered tool call in the message list. There is no synthetic assistant explanation.
- The step cap counts AI messages that contain tool calls, including the current one. The 15th request is not executed, so fourteen tool rounds can complete.
- The local client targets an OpenAI-compatible server with a placeholder API key. The model weights are outside this process.
- Thread memory belongs to a checkpointer supplied by the caller. The graph package only normalizes `thread_id`.

## Control flow

```text
Human message
    |
    v
agent
    |-- no tool calls, repeated call, or 15th tool request --> END
    |
    v
tools (ToolNode)
    |
    v
process_and_guard
    |
    v
agent
```

`workspace_id` may sit on the input state. Nodes do not read it. A tool built for one workspace keeps that id in its closure.

## Boundaries

This package does not:

- construct `StructuredTool`s or call `APIExecutionService` itself;
- choose which workspace rules apply;
- convert units or extract `source_path`;
- write `agent_runs` or audit rows;
- create a checkpointer;
- implement a planner that decomposes a task before any tool call.

The API layer is the composition root for those pieces.

## Controls in scope

- An empty `thread_id` raises `ValueError` before a run config is returned.
- Stream-writer failures do not fail the node.
- The guard does not treat `None` as a measurement. It does evaluate `0`.
- A non-JSON tool string is left unchanged.
- Repeat detection compares tool name and argument dicts. It does not compare the current message to itself.
- The system prompt used for a model call is not persisted as a state message unless the caller already put a `SystemMessage` first.

These controls do not authenticate the user or prove that a tool belongs to `state["workspace_id"]`.

## Alternatives deferred

- Compiling `create_synthesizer_node`: not wired. Its `system_prompt` parameter is also unused.
- A plan-and-solve graph that fills `current_task` and `task_results`: the fields exist and no node assigns them.
- Clearing alerts at the start of a turn: not implemented.
- A message that explains a loop cap: not implemented. The graph ends on the tool-call message.
- Field-path guards: deferred to a caller that maps the payload before `RuleEvaluator`. This node does not call `FieldMappingService`.
- Reading `LOCAL_LLM` credentials other than the base URL and model name: the key remains the literal `lm-studio`.

## Consequences

A caller that wants memory must pass both a checkpointer and a thread config. A caller that wants a critical flag to mean "this turn" must reset it before invoke. A caller that wants the third identical tool call to run cannot rely on this router.

`plan` after a finished answer is a completed log of the calls the model happened to emit. It is not evidence that a planner node ran.
