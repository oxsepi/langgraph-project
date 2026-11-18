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
