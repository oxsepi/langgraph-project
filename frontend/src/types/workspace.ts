export type LLMProviderType =
  | "lm_studio"
  | "ollama"
  | "gemini"
  | "groq"
  | "openrouter"
  | "openai"
  | "custom";

export interface LLMConfigItem {
  provider: LLMProviderType | string;
  model_name: string;
  base_url: string;
  temperature: number;
  api_key_secret_ref?: string | null;
  has_api_key: boolean;
}

export interface LLMConfigPayload {
  provider: LLMProviderType;
  model_name?: string;
  base_url?: string;
  temperature?: number;
  api_key_secret_ref?: string;
  api_key_value?: string;
}

export interface LLMTestResponse {
  ok: boolean;
  provider: string;
  model_name: string;
  latency_ms?: number | null;
  reply_preview?: string | null;
  error?: string | null;
}

export interface WorkspaceItem {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  system_prompt?: string | null;
  llm_config?: LLMConfigItem | null;
  status: "active" | "suspended" | "archived" | string;
}

export interface UpdateWorkspacePayload {
  name?: string;
  description?: string;
  system_prompt?: string | null;
  llm_config?: LLMConfigPayload;
}

export interface RetryConfig {
  max_retries?: number;
  backoff_seconds?: number;
  backoff_factor?: number;
}

export interface EndpointItem {
  id: string;
  api_source_id?: string | null;
  operation_key: string;
  name: string;
  description: string | null;
  http_method: "GET" | "POST" | "PUT" | "DELETE" | string;
  path: string;
  is_enabled: boolean;
  retry_config?: RetryConfig;
}

export interface CreateEndpointPayload {
  operation_key: string;
  name: string;
  description?: string;
  http_method: string;
  path: string;
  source_id?: string;
  is_enabled?: boolean;
  parameters?: ParameterDefinition[];
}

export interface UpdateEndpointPayload {
  operation_key?: string;
  name?: string;
  description?: string;
  http_method?: string;
  path?: string;
  is_enabled?: boolean;
  parameters?: ParameterDefinition[];
  retry_config?: RetryConfig;
}

export interface APISourceItem {
  id: string;
  workspace_id: string;
  name: string;
  base_url: string;
  version: string | null;
  status: string;
  description: string | null;
  auth_type: "none" | "api_key" | "bearer" | string;
  auth_header: string | null;
  auth_param: string | null;
  auth_placement: string | null;
  endpoints_count: number;
  created_at: string;
}

export interface AuthConfigPayload {
  auth_type: "none" | "api_key" | "bearer" | "basic" | "oauth2";
  header_name?: string;
  param_name?: string;
  placement?: "header" | "query";
  username?: string;
  token_url?: string;
  client_id?: string;
  scope?: string;
  secret_ref?: string;
  secret_value?: string;
}

export interface ParameterDefinition {
  name: string;
  location: "query" | "header" | "path" | "body";
  data_type: "string" | "integer" | "number" | "boolean" | "array" | "object";
  is_required: boolean;
  default_value?: string;
  description?: string;
}

export interface EndpointInputPayload {
  operation_key: string;
  name: string;
  http_method: string;
  path: string;
  description?: string;
  parameters?: ParameterDefinition[];
}

export interface RuleInputPayload {
  metric_key: string;
  name: string;
  operator: string;
  threshold: unknown;
  severity: "INFO" | "WARNING" | "CRITICAL";
  message: string;
  unit?: string;
}

export interface CreateAPISourcePayload {
  name: string;
  base_url: string;
  version?: string;
  description?: string;
  auth: AuthConfigPayload;
  initial_endpoints?: EndpointInputPayload[];
  initial_rules?: RuleInputPayload[];
}

export interface OpenAPIPreviewParameter {
  name: string;
  location: string;
  data_type: string;
  is_required: boolean;
  default_value?: unknown;
  description?: string | null;
}

export interface OpenAPIPreviewEndpoint {
  operation_key: string;
  name: string;
  http_method: string;
  path: string;
  description: string;
  parameters: OpenAPIPreviewParameter[];
  has_request_body: boolean;
  has_response_schema: boolean;
}

export interface OpenAPIPreviewAuth {
  auth_type: "none" | "api_key" | "bearer" | string;
  header_name: string;
  param_name: string;
  placement: "header" | "query" | string;
  secret_ref?: string | null;
}

export interface OpenAPIPreviewResponse {
  spec_version: string;
  source_name: string;
  version: string;
  description?: string | null;
  base_url: string;
  auth: OpenAPIPreviewAuth;
  endpoints: OpenAPIPreviewEndpoint[];
  warnings: string[];
}

export interface ImportOpenAPISourceOptions {
  source_name?: string;
  base_url?: string;
  selected_operation_keys?: string[];
  auth_type?: string;
  header_name?: string;
  param_name?: string;
  placement?: string;
  secret_ref?: string;
  secret_value?: string;
}

export interface EndpointRuleItem {
  rule_id: string;
  mapping_id: string;
  endpoint_id: string;
  endpoint_version_id: string;
  metric_definition_id: string;
  metric_key: string;
  name: string;
  source_path: string;
  operator: string;
  threshold: unknown;
  severity: "INFO" | "WARNING" | "CRITICAL" | string;
  message: string;
  unit?: string | null;
  source_unit?: string | null;
  when_path?: string | null;
  when_equals?: unknown;
  monitor_interval_seconds?: number | null;
  monitor_parameters?: Record<string, unknown> | null;
  monitor_enabled?: boolean;
  is_active: boolean;
}

export interface CreateEndpointRulePayload {
  source_path: string;
  operator: string;
  threshold: unknown;
  severity: "INFO" | "WARNING" | "CRITICAL";
  message: string;
  name?: string;
  metric_key?: string;
  unit?: string;
  source_unit?: string;
  when_path?: string;
  when_equals?: unknown;
  monitor_interval_seconds?: number;
  monitor_parameters?: Record<string, unknown>;
  monitor_enabled?: boolean;
}

export interface TestEndpointRulePayload {
  sample_payload: unknown;
  source_path: string;
  operator: string;
  threshold: unknown;
  severity: "INFO" | "WARNING" | "CRITICAL";
  message: string;
  unit?: string;
  source_unit?: string;
  when_path?: string;
  when_equals?: unknown;
}

export interface TestEndpointRuleResponse {
  extracted_raw_value: unknown;
  evaluated_value: unknown;
  unit?: string | null;
  triggered: boolean;
  severity: string;
  message?: string | null;
  error?: string | null;
}

export interface EndpointParameterItem {
  name: string;
  location: string;
  data_type: string;
  is_required: boolean;
  default_value?: unknown;
  description?: string | null;
}

export interface DiscoveredPathItem {
  path: string;
  value_type: string;
  sample_value: unknown;
}

export interface EndpointDiscoverPathsResponse {
  sample_payload: unknown;
  paths: DiscoveredPathItem[];
  error?: string | null;
}


export interface HealthStatus {
  status: "healthy" | "degraded" | "unhealthy";
  version: string;
  database_connected: boolean;
  details: {
    database?: string;
    local_model?: string;
    model_name?: string;
    [key: string]: unknown;
  };
}
