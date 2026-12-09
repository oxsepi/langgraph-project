from __future__ import annotations

from typing import Any, Literal
import uuid
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Health check response schema."""
    status: Literal["healthy", "degraded", "unhealthy"] = "healthy"
    version: str = "0.1.0"
    database_connected: bool = True
    details: dict[str, Any] = Field(default_factory=dict)


class AgentStep(BaseModel):
    """Single reasoning or execution step of the agent."""
    step_type: Literal["human", "ai_thought", "tool_call", "tool_result"]
    content: str | None = None
    tool_name: str | None = None
    tool_args: dict[str, Any] | None = None
    tool_output: dict[str, Any] | str | None = None


class AgentAlert(BaseModel):
    """Safety alert triggered by data guard node."""
    rule_id: str
    metric: str
    observed_value: Any
    threshold: Any
    severity: str
    message: str


class AgentQueryRequest(BaseModel):
    """Request payload for executing an agent query."""
    prompt: str = Field(..., min_length=1, description="Natural language query or instruction")
    workspace_id: uuid.UUID = Field(..., description="Target workspace ID for data scoping")
    session_id: uuid.UUID | None = Field(default=None, description="Optional conversational session/thread ID")
    enable_chart: bool = Field(default=False, description="Explicitly request interactive chart output")
    enable_rule_proposal: bool = Field(default=False, description="Explicitly enable deterministic monitoring rule proposal tool")


class AgentQueryResponse(BaseModel):
    """Response payload containing agent answer and detailed execution trace."""
    answer: str = Field(..., description="Final synthesized text answer from the agent")
    workspace_id: uuid.UUID
    session_id: uuid.UUID | None = Field(default=None, description="Conversation session/thread ID")
    steps: list[AgentStep] = Field(default_factory=list, description="Execution steps trace")
    plan: list[dict[str, Any]] = Field(default_factory=list, description="Sub-task decomposition plan")
    alerts: list[AgentAlert] = Field(default_factory=list, description="Triggered safety alerts")
    has_critical_violation: bool = False


class LLMConfigInput(BaseModel):
    """Dynamic LLM provider configuration for a workspace (secrets stored in .env only)."""
    provider: Literal["lm_studio", "ollama", "gemini", "groq", "openrouter", "openai", "custom"] = "lm_studio"
    model_name: str | None = None
    base_url: str | None = None
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    api_key_secret_ref: str | None = None
    api_key_value: str | None = None


class LLMConfigResponse(BaseModel):
    """Sanitized LLM provider configuration returned to the UI (never returns raw secrets)."""
    provider: str = "lm_studio"
    model_name: str
    base_url: str
    temperature: float = 0.0
    api_key_secret_ref: str | None = None
    has_api_key: bool = False


class LLMTestResponse(BaseModel):
    """Live connectivity test result for a candidate or saved LLM configuration."""
    ok: bool
    provider: str
    model_name: str
    latency_ms: float | None = None
    reply_preview: str | None = None
    error: str | None = None


class WorkspaceItemResponse(BaseModel):
    """Workspace summary for front-end selector."""
    id: uuid.UUID
    name: str
    slug: str
    description: str | None = None
    system_prompt: str | None = None
    llm_config: LLMConfigResponse | None = None
    status: str = "active"


class CreateWorkspaceRequest(BaseModel):
    """Payload to create a new isolated workspace owned by the current user."""
    name: str = Field(..., min_length=2, max_length=150)
    description: str | None = Field(default=None, max_length=1000)


class UpdateWorkspaceRequest(BaseModel):
    """Payload to update workspace attributes, custom system prompt, and LLM provider."""
    name: str | None = None
    description: str | None = None
    system_prompt: str | None = None
    llm_config: LLMConfigInput | None = None


class EndpointItemResponse(BaseModel):
    """Endpoint detail summary for workspace inspection."""
    id: uuid.UUID
    api_source_id: uuid.UUID | None = None
    operation_key: str
    name: str
    description: str | None = None
    http_method: str
    path: str
    is_enabled: bool = True
    retry_config: dict[str, Any] | None = None


class CreateEndpointRequest(BaseModel):
    """Payload to register a new dynamic endpoint in a workspace."""
    operation_key: str = Field(..., min_length=2, max_length=100)
    name: str = Field(..., min_length=2, max_length=150)
    description: str | None = None
    http_method: str = Field(default="GET")
    path: str = Field(default="/")
    parameters: list[ParameterInput] = Field(default_factory=list)


class UpdateEndpointRequest(BaseModel):
    """Payload to update an existing dynamic endpoint."""
    name: str | None = None
    operation_key: str | None = None
    description: str | None = None
    http_method: str | None = None
    path: str | None = None
    is_enabled: bool | None = None
    parameters: list[ParameterInput] | None = None
    retry_config: dict[str, Any] | None = None


class AuthConfigInput(BaseModel):
    """Authentication configuration for registering an API Source."""
    auth_type: Literal["none", "api_key", "bearer", "basic", "oauth2"] = "none"
    header_name: str = "X-API-Key"
    param_name: str | None = None
    placement: Literal["header", "query"] = "header"
    username: str | None = None
    token_url: str | None = None
    client_id: str | None = None
    scope: str | None = None
    secret_ref: str | None = None
    secret_value: str | None = None


class ParameterInput(BaseModel):
    """Parameter definition for an API endpoint."""
    name: str
    location: Literal["query", "header", "path", "body"] = "query"
    data_type: Literal["string", "integer", "number", "boolean", "array", "object"] = "string"
    is_required: bool = False
    default_value: str | None = None
    description: str | None = None


class EndpointInput(BaseModel):
    """Initial endpoint definition bundled inside source creation."""
    operation_key: str = Field(..., min_length=2, max_length=100)
    name: str = Field(..., min_length=2, max_length=150)
    http_method: str = "GET"
    path: str = "/"
    description: str | None = None
    parameters: list[ParameterInput] = Field(default_factory=list)


class RuleInput(BaseModel):
    """Declarative safety rule input associated with an API metric."""
    metric_key: str = Field(..., min_length=2, max_length=100)
    name: str = Field(..., min_length=2, max_length=150)
    operator: str = ">"
    threshold: Any = 0
    severity: Literal["INFO", "WARNING", "CRITICAL"] = "WARNING"
    message: str
    unit: str | None = None


class CreateAPISourceRequest(BaseModel):
    """Comprehensive payload to register a new API Source, auth, endpoints, and rules."""
    name: str = Field(..., min_length=2, max_length=150)
    base_url: str = Field(..., min_length=5)
    version: str | None = "v1"
    description: str | None = None
    auth: AuthConfigInput = Field(default_factory=AuthConfigInput)
    initial_endpoints: list[EndpointInput] = Field(default_factory=list)
    initial_rules: list[RuleInput] = Field(default_factory=list)


class APISourceItemResponse(BaseModel):
    """API Source summary with credentials metadata for UI inspection."""
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    base_url: str
    version: str | None = None
    status: str = "active"
    description: str | None = None
    auth_type: str = "none"
    auth_header: str | None = None
    auth_param: str | None = None
    auth_placement: str | None = None
    endpoints_count: int = 0
    created_at: str


class RuleItemResponse(BaseModel):
    """Declarative safety rule definition for front-end display."""
    rule_id: str
    metric: str
    operator: str
    threshold: Any
    severity: str
    message: str
    unit: str | None = None
    metric_name: str | None = None
    source_path: str | None = None
    endpoint_operation_key: str | None = None
    when_path: str | None = None
    when_equals: Any = None
    monitor_interval_seconds: int | None = None
    monitor_parameters: dict[str, Any] | None = None
    monitor_enabled: bool = False


class AuditEventItemResponse(BaseModel):
    """Immutable audit trail event response."""
    id: uuid.UUID
    workspace_id: uuid.UUID | None = None
    actor_type: str
    event_category: str
    severity: str
    action: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class AgentRunItemResponse(BaseModel):
    """Agent execution run record response."""
    id: uuid.UUID
    workspace_id: uuid.UUID
    prompt: str
    status: str
    total_steps: int
    latency_ms: float | None = None
    token_usage: dict[str, Any] = Field(default_factory=dict)
    final_response: str | None = None
    created_at: str


class OpenAPIPreviewParameter(BaseModel):
    """Parsed parameter preview item from an OpenAPI/Swagger file."""
    name: str
    location: str
    data_type: str
    is_required: bool
    default_value: Any = None
    description: str | None = None


class OpenAPIPreviewEndpoint(BaseModel):
    """Parsed endpoint preview item from an OpenAPI/Swagger file."""
    operation_key: str
    name: str
    http_method: str
    path: str
    description: str
    parameters: list[OpenAPIPreviewParameter] = Field(default_factory=list)
    has_request_body: bool = False
    has_response_schema: bool = False


class OpenAPIPreviewAuth(BaseModel):
    """Inferred authentication configuration from specification."""
    auth_type: str = "none"
    header_name: str = "X-API-Key"
    param_name: str = "api_key"
    placement: str = "header"
    secret_ref: str | None = None


class OpenAPIPreviewResponse(BaseModel):
    """Dry-run preview response for an uploaded OpenAPI/Swagger/Postman specification."""
    spec_version: str
    source_name: str
    version: str
    description: str | None = None
    base_url: str
    auth: OpenAPIPreviewAuth
    endpoints: list[OpenAPIPreviewEndpoint] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class OpenAPIURLPreviewRequest(BaseModel):
    """Dry-run preview request fetching an OpenAPI/Swagger/Postman spec from a remote URL."""
    url: str = Field(..., min_length=8)


class OpenAPIURLImportRequest(BaseModel):
    """Import an OpenAPI/Swagger/Postman specification directly from an HTTP(S) URL."""
    url: str = Field(..., min_length=8)
    source_name: str | None = None
    base_url: str | None = None
    selected_operation_keys: list[str] | None = None
    auth_type: str | None = None
    header_name: str | None = None
    param_name: str | None = None
    placement: str | None = None
    secret_ref: str | None = None
    secret_value: str | None = None


class EndpointRuleCreateRequest(BaseModel):
    """Request payload for creating a dynamic JSON-path deterministic rule on an endpoint."""
    source_path: str = Field(..., min_length=1, max_length=500)
    operator: str = Field(..., description="Rule operator: >, <, >=, <=, ==, !=, between, outside")
    threshold: Any = Field(..., description="Threshold scalar or [min, max] list")
    severity: str = Field(default="WARNING", description="INFO, WARNING, or CRITICAL")
    message: str = Field(..., min_length=1)
    name: str | None = Field(default=None, max_length=150)
    metric_key: str | None = Field(default=None, max_length=100)
    unit: str | None = Field(default=None, max_length=50)
    source_unit: str | None = Field(default=None, max_length=50)
    when_path: str | None = Field(default=None, max_length=500)
    when_equals: Any = None
    monitor_interval_seconds: int | None = Field(default=None, ge=10)
    monitor_parameters: dict[str, Any] | None = None
    monitor_enabled: bool | None = None


class EndpointRuleItemResponse(BaseModel):
    """Dynamic endpoint rule bound via APIFieldMapping and MetricDefinition."""
    rule_id: str
    mapping_id: uuid.UUID
    endpoint_id: uuid.UUID
    endpoint_version_id: uuid.UUID
    metric_definition_id: uuid.UUID
    metric_key: str
    name: str
    source_path: str
    operator: str
    threshold: Any
    severity: str
    message: str
    unit: str | None = None
    source_unit: str | None = None
    when_path: str | None = None
    when_equals: Any = None
    monitor_interval_seconds: int | None = None
    monitor_parameters: dict[str, Any] | None = None
    monitor_enabled: bool = False
    is_active: bool = True


class EndpointRuleTestRequest(BaseModel):
    """Dry-run request to test a JSON path, unit conversion, and rule against a sample payload."""
    sample_payload: Any
    source_path: str = Field(..., min_length=1, max_length=500)
    operator: str = Field(default=">")
    threshold: Any
    severity: str = Field(default="WARNING")
    message: str = Field(default="Rule condition triggered.")
    unit: str | None = None
    source_unit: str | None = None
    when_path: str | None = None
    when_equals: Any = None


class EndpointRuleTestResponse(BaseModel):
    """Result of dry-run endpoint rule evaluation."""
    extracted_raw_value: Any = None
    evaluated_value: Any = None
    unit: str | None = None
    triggered: bool = False
    severity: str = "WARNING"
    message: str | None = None
    error: str | None = None


class EndpointParameterItemResponse(BaseModel):
    """Parameter schema for an endpoint's active version."""
    name: str
    location: str
    data_type: str
    is_required: bool
    default_value: Any = None
    description: str | None = None


class DiscoveredPathItem(BaseModel):
    """Single leaf JSON path discovered from a live endpoint response."""
    path: str
    value_type: str
    sample_value: Any = None


class EndpointDiscoverPathsRequest(BaseModel):
    """Parameters sent in a live probe request to discover response JSON paths."""
    parameters: dict[str, Any] = Field(default_factory=dict)
    json_body: dict[str, Any] | None = None


class EndpointDiscoverPathsResponse(BaseModel):
    """Response from live endpoint probe containing raw sample payload and extracted JSON paths."""
    sample_payload: Any = None
    paths: list[DiscoveredPathItem] = Field(default_factory=list)
    error: str | None = None


class MonitorUpdateRequest(BaseModel):
    """Update background timer settings for an existing rule."""
    monitor_enabled: bool | None = None
    monitor_interval_seconds: int | None = Field(default=None, ge=10)
    monitor_parameters: dict[str, Any] | None = None


class MonitorStatusResponse(BaseModel):
    """Current background scheduler status, per-rule states, and live triggered alerts."""
    running: bool
    rule_states: dict[str, dict[str, Any]] = Field(default_factory=dict)
    recent_alerts: list[dict[str, Any]] = Field(default_factory=list)

