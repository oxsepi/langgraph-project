# Project Evolution & Development History

## 1. Initial Idea

The initial goal of this project was to define and develop an Agentic AI project using LangGraph and local large language models (LLMs).

The first concept was an agent that could retrieve information from external APIs, analyze the returned data, and generate an appropriate response.

At this stage, the main focus was on connecting the agent to APIs and using an LLM to interpret the retrieved information.

## 2. Building an Isolated API Integration Layer

The first implementation step was to create an isolated layer for API communication.

This layer was built with HTTPX and was responsible for sending requests, handling API communication, and performing initial validation of the returned data.

A simple LangGraph graph was also implemented to pass the retrieved information to an LLM and generate a response.

Once this initial version was working, an architectural limitation became apparent: the system was essentially an API-calling mechanism that used an LLM to produce a response. The LLM had a limited role in controlling the process or making decisions.

## 3. Moving Toward Agentic Decision-Making

To address this limitation, the system was changed to support the use of multiple APIs.

Instead of relying on a predefined API call, the LLM became responsible for deciding which API or tool should be used to retrieve the information required by the user's request.

This change gave the LLM a more active role in the system. It was no longer limited to analyzing retrieved data; it could also select the tools needed to obtain that data.

However, the available APIs and endpoints were still defined directly in the source code. This created another limitation: adding or changing an API required code modifications.

## 4. Making API Sources Configurable

The next design decision was to make API sources configurable rather than hardcoded.

The intended system would allow API sources, endpoints, and their configurations to be registered, edited, and managed without changing the application code.

This requirement introduced a database layer into the architecture. PostgreSQL was selected as the database system, and the initial data model was designed.

The initial design contained approximately 18 tables for different parts of the system, including API sources, endpoints, data, system logs, users, workspaces, and their relationships.

This was an important shift in the project's direction. The system was moving from a fixed collection of API integrations toward an extensible infrastructure in which data sources could be configured and managed dynamically.

## 5. Introducing Workspaces and Multi-Tenant Resource Management

Once the database layer was introduced, the system could support a more structured model for users, workspaces, and resources.

A workspace represents an independent working environment. The intended relationship is many-to-many: a user can belong to multiple workspaces, and a workspace can contain multiple users.

Each workspace has its own collection of API sources and endpoints. These resources belong to that workspace and are not shared with other workspaces by default.

The workspace administrator is responsible for managing workspace membership and the API sources and endpoints available within that workspace.

This design allows different workspaces to use the same underlying platform while maintaining separate resources and configurations.

It also changed the overall purpose of the project. Instead of building one specific agent, the goal became building an infrastructure on which different agents could be configured and used in different workspaces.

## 6. Developing the Application Layer

As the database and resource-management capabilities expanded, an Application layer was introduced.

Its purpose is to connect the stored configuration and resources with the parts of the system that execute operations.

The responsibilities developed or planned for this layer include:

- Listing and managing registered API sources.
- Accessing endpoint definitions and their configurations.
- Extracting required information from raw API responses.
- Preparing data for use by other parts of the application.
- Creating tools that can be used by the agent graph.

This separation allows the graph to use registered resources without depending directly on the internal database structure.

## 7. Introducing the Processing Layer

As the system grew, it became clear that API responses could have different structures and might not be ready for direct analysis.

A separate Processing layer was therefore introduced to prepare and process data before it is used by other parts of the system.

Its responsibilities include:

- Data normalization.
- Data validation.
- Preparing information for subsequent processing.
- Applying deterministic rules to data.
- Managing processing results.

One of the main goals of this layer is to support configurable, or soft-coded, deterministic rules.

Rather than implementing every rule directly in source code, the intended design is to let users define rules for selected data fields using operators registered in the database.

This capability is not yet fully implemented.

## 8. Deterministic Rules and Periodic Monitoring

An important direction for the project is to support periodic monitoring without requiring the agent graph or an LLM to run for every check.

For example, in an industrial or engineering environment, sensor readings such as pressure or temperature may be available through an API. The system could retrieve a selected value at a defined interval, such as every five minutes, and compare it against a configured threshold. If the value crosses that threshold, the system could generate an alert.

The same approach could be used in other domains. For example, the system could periodically retrieve an exchange rate and generate an alert when the rate moves beyond a configured boundary.

The architectural motivation is to separate predictable, repetitive checks from tasks that require flexible reasoning.

This separation is intended to:

- Reduce dependence on LLMs for repetitive monitoring tasks.
- Reduce processing time and token consumption.
- Avoid using an agent graph for checks that can be performed deterministically.
- Reduce the risk of LLM errors in decisions governed by explicit rules.
- Allow monitoring to operate independently of an interactive agent request.

In this model, deterministic processing handles predefined conditions, while the agent graph is used for tasks such as interpreting complex requests, selecting tools, and carrying out multi-step reasoning.

The rule-definition mechanism and its user interface are still under development. The complete monitoring design, including operational concerns such as unavailable APIs, stale data, and repeated alerts, also remains to be finalized.

## 9. Evolution of the Agent Graph

The graph architecture has also evolved during development.

The initial implementation used a simple ReAct graph.

It was later changed to a Flat ReAct Loop, allowing the agent to repeatedly decide which tool to use, execute that tool, and continue the interaction when additional steps are required.

The next planned step is to explore Plan-and-Solve and task decomposition.

The intention is to enable the agent to break complex requests into smaller tasks, organize those tasks into an execution plan, carry them out, and combine the results.

This is a future development goal and should not be considered an implemented capability at the current stage.

## 10. Separating the Backend and Frontend

As the architecture and feature set expanded, a dedicated user interface became necessary for managing the system.

The project therefore moved toward a separate backend and frontend architecture.

FastAPI was selected for the backend, while React was used to develop the frontend.

Because of time constraints, the backend API and frontend were developed in parallel with the assistance of a development harness.

The purpose of this separation is to provide an independent interface for managing users, workspaces, API resources, configurations, and other system capabilities.

## 11. Recent Completed Capabilities

Since the initial backend/frontend split, several core infrastructure capabilities have been implemented and verified end-to-end:

- **Dynamic JSON-Path Endpoint Rules & Live Path Discovery:** Removed hardcoded fallback safety rules (`pressure_psi`) in favor of endpoint-scoped declarative rules stored via `APIFieldMapping` + `MetricDefinition`. Users can probe any registered endpoint live (`discover-paths`) to inspect response JSON paths, define conditional filters (`when_path == when_equals`), optional unit conversions (`source_unit` -> `target_unit`), and dry-run rules before saving.
- **Unified Data Guard Pipeline:** `DataGuardPipeline` now chains `FieldMappingService` (with `UnitConverter` integration) and `RuleEvaluator` (with numeric-string coercion) so tool outputs are evaluated deterministically during agent runs and background checks.
- **Scheduled Background Threshold Monitoring:** `RuleMonitorService` runs inside FastAPI's `lifespan` loop to periodically poll monitored endpoints on user-configured intervals, evaluate their rules without LLM involvement, raise live advisory/critical alerts, and log violations to the audit trail.
- **OpenAPI 3.x, Swagger 2.0, and Postman Collection v2.1 Import:** `OpenAPIImportService` parses JSON/YAML specifications from either file upload or remote URL (with `$ref` resolution, `allOf`/`oneOf`/`anyOf` schema merging, and Postman v2.1 normalization), previews endpoints, and registers sources, auth configs, endpoints, and parameters in one flow.
- **Live Execution Trace UI & WebSocket Streaming:** Replaced the heavy React Flow graph (`@xyflow/react`) with a compact scrollable `LiveExecutionStepper` and switched real-time agent streaming to WebSocket (`/api/agent/ws/stream`) to eliminate HTTP proxy/antivirus buffering.
- **Plan-and-Solve Task Decomposition:** Added `planner`, `advance_plan`, and `synthesizer` nodes to `StateGraph`, decomposing multi-part prompts into sequential sub-tasks with lean per-task context so even small local LLMs reliably complete every sub-task before final synthesis.
- **Enterprise Auth, Retry Policy & Interactive Charts:** Added `API Key` query placement, `Basic Auth`, `OAuth2 Client Credentials` (`OAuth2TokenManager` with thread-safe caching/auto-refresh), `retry_config` exponential backoff (with UI controls), Alembic migration for `agent_runs.session_id`, workspace-scoped filtering on rules/audit/runs, and lazy-loaded interactive `Recharts` visualizations (`ChartBlock`).

## 12. Remaining Goals

Important remaining goals include:

- Adding user authentication (JWT/RBAC), SSRF protection, and encrypted secret storage for multi-tenant production deployment.
- Persisting extracted metric time-series into `measurements` for historical trend charts.
- Adding Human-in-the-Loop approval (`interrupt`) for mutating API endpoints (`POST`/`PUT`/`DELETE`) and `pagination_config` support.
- Adding automated frontend tests (`Vitest`/`Playwright`) and CI/CD workflows.

## 13. Long-Term Vision

The long-term goal is to build a modular and extensible infrastructure for creating and running agents using LangGraph and local LLMs.

Within this infrastructure, users can work in separate workspaces, configure their own API sources and endpoints, and build agents that retrieve, process, and analyze information from those sources.

The system is also intended to combine deterministic rule-based processing with LLM-driven reasoning. Predictable and repetitive tasks can be handled by configurable rules, while tasks that require interpretation, tool selection, or multi-step reasoning can be handled by agents.

The project is therefore intended to become more than an agent that calls APIs. Its broader purpose is to provide an infrastructure for managing data sources, creating tools, processing information, and developing different agents within separate workspaces.
