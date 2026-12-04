export interface WorkspaceItem {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  system_prompt?: string | null;
  status: "active" | "suspended" | "archived" | string;
}

export interface UpdateWorkspacePayload {
  name?: string;
  description?: string;
  system_prompt?: string | null;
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
  auth_type: "none" | "api_key" | "bearer";
  header_name?: string;
  param_name?: string;
  placement?: "header" | "query";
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
