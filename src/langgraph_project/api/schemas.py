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
