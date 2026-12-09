import { SafetyAlert } from "./rules";

export interface AgentStep {
  step_type: "human" | "ai_thought" | "tool_call" | "tool_result";
  content?: string | null;
  tool_name?: string | null;
  tool_args?: Record<string, unknown> | null;
  tool_output?: Record<string, unknown> | string | null;
}

export interface PlanItem {
  id: number;
  description?: string;
  tool?: string;
  args?: Record<string, unknown>;
  status: "pending" | "planned" | "executing" | "completed" | "failed";
}

export interface AgentQueryRequest {
  prompt: string;
  workspace_id: string;
  session_id?: string | null;
  enable_chart?: boolean;
  enable_rule_proposal?: boolean;
}

export interface AgentQueryResponse {
  answer: string;
  workspace_id: string;
  session_id?: string | null;
  steps: AgentStep[];
  plan?: PlanItem[];
  alerts: SafetyAlert[];
  has_critical_violation: boolean;
}

// Server-Sent Events (SSE) Stream Types
export interface StartEvent {
  event: "start";
  prompt: string;
  workspace_id: string;
  session_id?: string | null;
}

export interface ContextLoadedEvent {
  event: "context_loaded";
  tools_count: number;
  tool_names: string[];
  memory_turns: number;
  has_summary: boolean;
  rules_count: number;
}

export interface NodeStartedEvent {
  event: "node_started";
  node: "planner" | "agent" | "tools" | "process_and_guard" | "synthesizer";
  round?: number;
  stage: string;
  title: string;
  detail?: string;
  tools?: string[];
}

export interface ToolExecutingEvent {
  event: "tool_executing";
  tool: string;
  args?: Record<string, unknown>;
}

export interface GuardCheckedEvent {
  event: "guard_checked";
  alerts: SafetyAlert[];
  has_critical_violation: boolean;
  rules_evaluated: number;
}

export interface PlanCreatedEvent {
  event: "plan_created";
  plan: PlanItem[];
}

export interface ToolCallEvent {
  event: "tool_call";
  tool: string;
  args: Record<string, unknown>;
}

export interface ToolResultEvent {
  event: "tool_result";
  tool_name?: string | null;
  tool_output: Record<string, unknown> | string | null;
  alerts: SafetyAlert[];
  has_critical_violation: boolean;
}

export interface AIMessageEvent {
  event: "ai_message";
  content: string;
}

export interface CompletedEvent {
  event: "completed";
  workspace_id: string;
  session_id?: string | null;
}

export interface ErrorEvent {
  event: "error";
  message: string;
}

export type AgentStreamEvent =
  | StartEvent
  | ContextLoadedEvent
  | NodeStartedEvent
  | ToolExecutingEvent
  | GuardCheckedEvent
  | PlanCreatedEvent
  | ToolCallEvent
  | ToolResultEvent
  | AIMessageEvent
  | CompletedEvent
  | ErrorEvent;
