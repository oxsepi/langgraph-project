export interface SafetyRule {
  rule_id: string;
  metric: string;
  operator: string;
  threshold: number | string | boolean | unknown[];
  severity: "INFO" | "WARNING" | "CRITICAL" | string;
  message: string;
  unit?: string | null;
  source_path?: string | null;
  endpoint_operation_key?: string | null;
  when_path?: string | null;
  when_equals?: unknown;
  monitor_interval_seconds?: number | null;
  monitor_parameters?: Record<string, unknown> | null;
  monitor_enabled?: boolean;
}

export interface MonitorRuleState {
  metric_key: string;
  rule_id: string;
  endpoint_operation_key: string;
  last_checked_at: string;
  last_status: "ok" | "triggered" | "error" | string;
  last_value?: unknown;
  last_error?: string | null;
}

export interface MonitorAlertItem {
  id: string;
  rule_id: string;
  metric: string;
  endpoint_operation_key: string;
  source_path: string;
  observed_value: unknown;
  threshold: unknown;
  severity: "INFO" | "WARNING" | "CRITICAL" | string;
  message: string;
  triggered_at: string;
}

export interface MonitorStatusResponse {
  running: boolean;
  rule_states: Record<string, MonitorRuleState>;
  recent_alerts: MonitorAlertItem[];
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

export interface MeasurementMetricSummary {
  metric_key: string;
  metric_name: string;
  unit?: string | null;
  entity_type: string;
  entity_key: string;
  point_count: number;
  latest_at: string;
}

export interface MeasurementPoint {
  id: string;
  observed_at: string;
  value: number | string | boolean | unknown;
  unit?: string | null;
  metric_key: string;
  metric_name: string;
  entity_type: string;
  entity_key: string;
  quality: string;
}

