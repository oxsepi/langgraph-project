export interface SafetyRule {
  rule_id: string;
  metric: string;
  operator: string;
  threshold: number | string | boolean;
  severity: "INFO" | "WARNING" | "CRITICAL" | string;
  message: string;
}

export interface SafetyAlert {
  rule_id: string;
  metric: string;
  observed_value: unknown;
  threshold: unknown;
  severity: "INFO" | "WARNING" | "CRITICAL" | string;
  message: string;
}

export interface AuditEventItem {
  id: string;
  workspace_id?: string | null;
  actor_type: string;
  event_category: string;
  severity: "INFO" | "WARNING" | "CRITICAL" | string;
  action: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AgentRunItem {
  id: string;
  workspace_id: string;
  prompt: string;
  status: string;
  total_steps: number;
  latency_ms?: number | null;
  token_usage: Record<string, unknown>;
  final_response?: string | null;
  created_at: string;
}

