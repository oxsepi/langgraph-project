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


class AgentQueryResponse(BaseModel):
    """Response payload containing agent answer and detailed execution trace."""
    answer: str = Field(..., description="Final synthesized text answer from the agent")
    workspace_id: uuid.UUID
    steps: list[AgentStep] = Field(default_factory=list, description="Execution steps trace")
    alerts: list[AgentAlert] = Field(default_factory=list, description="Triggered safety alerts")
    has_critical_violation: bool = False


class WorkspaceItemResponse(BaseModel):
    """Workspace summary for front-end selector."""
    id: uuid.UUID
    name: str
    slug: str
    description: str | None = None
    status: str = "active"


class EndpointItemResponse(BaseModel):
    """Endpoint detail summary for workspace inspection."""
    id: uuid.UUID
    operation_key: str
    name: str
    description: str | None = None
    http_method: str
    path: str
    is_enabled: bool = True


class CreateEndpointRequest(BaseModel):
    """Payload to register a new dynamic endpoint in a workspace."""
    operation_key: str = Field(..., min_length=2, max_length=100)
    name: str = Field(..., min_length=2, max_length=150)
    description: str | None = None
    http_method: str = Field(default="GET")
    path: str = Field(default="/")



class RuleItemResponse(BaseModel):
    """Declarative safety rule definition for front-end display."""
    rule_id: str
    metric: str
    operator: str
    threshold: Any
    severity: str
    message: str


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

