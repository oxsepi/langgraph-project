import {
  HealthStatus,
  WorkspaceItem,
  UpdateWorkspacePayload,
  EndpointItem,
  CreateEndpointPayload,
  UpdateEndpointPayload,
  APISourceItem,
  CreateAPISourcePayload,
  RuleInputPayload,
  OpenAPIPreviewResponse,
  ImportOpenAPISourceOptions,
  EndpointRuleItem,
  CreateEndpointRulePayload,
  TestEndpointRulePayload,
  TestEndpointRuleResponse,
  EndpointParameterItem,
  EndpointDiscoverPathsResponse,
  LLMConfigPayload,
  LLMTestResponse,
} from "../types/workspace";
import {
  SafetyRule,
  AuditEventItem,
  AgentRunItem,
  MonitorStatusResponse,
  MeasurementMetricSummary,
  MeasurementPoint,
} from "../types/rules";
import { AgentQueryRequest, AgentQueryResponse } from "../types/agent";
import { AuthUser, getAuthToken, notifyUnauthorized } from "./authStorage";

const BASE_URL = "/api";

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
  default_workspace_id?: string | null;
}

export class APIClientError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = "APIClientError";
  }
}

async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getAuthToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return fetch(input, { ...init, headers });
}

async function handleResponse<T>(
  response: Response,
  options?: { skipUnauthorizedEvent?: boolean }
): Promise<T> {
  if (!response.ok) {
    if (response.status === 401 && !options?.skipUnauthorizedEvent) {
      notifyUnauthorized();
    }
    let errorDetail = response.statusText;
    try {
      const errJson = await response.json();
      errorDetail = errJson.detail || errJson.message || errorDetail;
    } catch {
      // Non-JSON error body
    }
    throw new APIClientError(response.status, errorDetail);
  }
  return response.json();
}

export async function loginUser(payload: {
  email: string;
  password: string;
}): Promise<AuthTokenResponse> {
  const res = await apiFetch(`${BASE_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<AuthTokenResponse>(res, { skipUnauthorizedEvent: true });
}

export async function registerUser(payload: {
  email: string;
  password: string;
  full_name: string;
  workspace_name?: string;
}): Promise<AuthTokenResponse> {
  const res = await apiFetch(`${BASE_URL}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<AuthTokenResponse>(res, { skipUnauthorizedEvent: true });
}

export async function fetchCurrentUser(): Promise<AuthUser> {
  const res = await apiFetch(`${BASE_URL}/auth/me`);
  return handleResponse<AuthUser>(res, { skipUnauthorizedEvent: true });
}

export async function createWorkspace(payload: {
  name: string;
  description?: string;
}): Promise<WorkspaceItem> {
  const res = await apiFetch(`${BASE_URL}/workspaces`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<WorkspaceItem>(res);
}

export interface AdminUserItem {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_platform_admin: boolean;
  workspaces_count: number;
  created_at: string;
}

export async function fetchAdminUsers(): Promise<AdminUserItem[]> {
  const res = await apiFetch(`${BASE_URL}/admin/users`);
  return handleResponse<AdminUserItem[]>(res);
}

export async function createAdminUser(payload: {
  email: string;
  password: string;
  full_name: string;
  is_platform_admin: boolean;
  workspace_name?: string;
}): Promise<AdminUserItem> {
  const res = await apiFetch(`${BASE_URL}/admin/users`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<AdminUserItem>(res);
}

export async function updateAdminUser(
  userId: string,
  payload: { is_platform_admin?: boolean; is_active?: boolean }
): Promise<AdminUserItem> {
  const res = await apiFetch(`${BASE_URL}/admin/users/${encodeURIComponent(userId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<AdminUserItem>(res);
}

export async function deleteAdminUser(userId: string): Promise<{ status: string; user_id: string }> {
  const res = await apiFetch(`${BASE_URL}/admin/users/${encodeURIComponent(userId)}`, {
    method: "DELETE",
  });
  return handleResponse<{ status: string; user_id: string }>(res);
}

export async function fetchHealth(): Promise<HealthStatus> {
  const res = await apiFetch(`${BASE_URL}/health`);
  return handleResponse<HealthStatus>(res);
}

export async function fetchWorkspaces(): Promise<WorkspaceItem[]> {
  const res = await apiFetch(`${BASE_URL}/workspaces`);
  return handleResponse<WorkspaceItem[]>(res);
}

export async function fetchWorkspaceEndpoints(workspaceId: string): Promise<EndpointItem[]> {
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/endpoints`);
  return handleResponse<EndpointItem[]>(res);
}

export async function fetchSafetyRules(workspaceId?: string): Promise<SafetyRule[]> {
  const url = workspaceId
    ? `${BASE_URL}/rules?workspace_id=${encodeURIComponent(workspaceId)}`
    : `${BASE_URL}/rules`;
  const res = await apiFetch(url);
  return handleResponse<SafetyRule[]>(res);
}

export async function deleteSafetyRule(
  metricKey: string,
  ruleId: string
): Promise<{ status: string; metric_key: string; rule_id: string }> {
  const res = await apiFetch(
    `${BASE_URL}/rules/${encodeURIComponent(metricKey)}/${encodeURIComponent(ruleId)}`,
    { method: "DELETE" }
  );
  return handleResponse<{ status: string; metric_key: string; rule_id: string }>(res);
}

export async function queryAgent(request: AgentQueryRequest): Promise<AgentQueryResponse> {
  const res = await apiFetch(`${BASE_URL}/agent/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
  return handleResponse<AgentQueryResponse>(res);
}

export async function createWorkspaceEndpoint(
  workspaceId: string,
  payload: CreateEndpointPayload
): Promise<EndpointItem> {
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/endpoints`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<EndpointItem>(res);
}

export async function fetchAuditEvents(
  severity?: string,
  workspaceId?: string
): Promise<AuditEventItem[]> {
  const params = new URLSearchParams();
  if (severity) params.set("severity", severity);
  if (workspaceId) params.set("workspace_id", workspaceId);
  const qs = params.toString();
  const url = qs ? `${BASE_URL}/audit-events?${qs}` : `${BASE_URL}/audit-events`;
  const res = await apiFetch(url);
  return handleResponse<AuditEventItem[]>(res);
}

export async function fetchAgentRuns(workspaceId?: string): Promise<AgentRunItem[]> {
  const url = workspaceId
    ? `${BASE_URL}/agent-runs?workspace_id=${encodeURIComponent(workspaceId)}`
    : `${BASE_URL}/agent-runs`;
  const res = await apiFetch(url);
  return handleResponse<AgentRunItem[]>(res);
}

export async function fetchWorkspaceSources(workspaceId: string): Promise<APISourceItem[]> {
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/sources`);
  return handleResponse<APISourceItem[]>(res);
}

export async function createWorkspaceSource(
  workspaceId: string,
  payload: CreateAPISourcePayload
): Promise<APISourceItem> {
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/sources`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<APISourceItem>(res);
}

export async function createWorkspaceRule(
  workspaceId: string,
  payload: RuleInputPayload
): Promise<SafetyRule> {
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/rules`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<SafetyRule>(res);
}

export async function createSourceEndpoint(
  sourceId: string,
  payload: CreateEndpointPayload
): Promise<EndpointItem> {
  const res = await apiFetch(`${BASE_URL}/sources/${sourceId}/endpoints`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<EndpointItem>(res);
}

export async function deleteAPISource(sourceId: string): Promise<{ status: string; source_id: string; name: string }> {
  const res = await apiFetch(`${BASE_URL}/sources/${sourceId}`, {
    method: "DELETE",
  });
  return handleResponse<{ status: string; source_id: string; name: string }>(res);
}

export async function deleteEndpoint(endpointId: string): Promise<{ status: string; endpoint_id: string; name: string }> {
  const res = await apiFetch(`${BASE_URL}/endpoints/${endpointId}`, {
    method: "DELETE",
  });
  return handleResponse<{ status: string; endpoint_id: string; name: string }>(res);
}

export async function updateEndpoint(
  endpointId: string,
  payload: UpdateEndpointPayload
): Promise<EndpointItem> {
  const res = await apiFetch(`${BASE_URL}/endpoints/${endpointId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<EndpointItem>(res);
}

export async function updateWorkspace(
  workspaceId: string,
  payload: UpdateWorkspacePayload
): Promise<WorkspaceItem> {
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<WorkspaceItem>(res);
}

export async function previewOpenAPISourceImport(
  workspaceId: string,
  file: File
): Promise<OpenAPIPreviewResponse> {
  const formData = new FormData();
  formData.append("file", file);
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/sources/import/preview`, {
    method: "POST",
    body: formData,
  });
  return handleResponse<OpenAPIPreviewResponse>(res);
}

export async function importOpenAPISource(
  workspaceId: string,
  file: File,
  options: ImportOpenAPISourceOptions = {}
): Promise<APISourceItem> {
  const formData = new FormData();
  formData.append("file", file);
  if (options.source_name !== undefined) formData.append("source_name", options.source_name);
  if (options.base_url !== undefined) formData.append("base_url", options.base_url);
  if (options.selected_operation_keys !== undefined) {
    formData.append("selected_operation_keys", JSON.stringify(options.selected_operation_keys));
  }
  if (options.auth_type !== undefined) formData.append("auth_type", options.auth_type);
  if (options.header_name !== undefined) formData.append("header_name", options.header_name);
  if (options.param_name !== undefined) formData.append("param_name", options.param_name);
  if (options.placement !== undefined) formData.append("placement", options.placement);
  if (options.secret_ref !== undefined) formData.append("secret_ref", options.secret_ref);
  if (options.secret_value !== undefined) formData.append("secret_value", options.secret_value);

  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/sources/import`, {
    method: "POST",
    body: formData,
  });
  return handleResponse<APISourceItem>(res);
}

export async function previewOpenAPIURLImport(
  workspaceId: string,
  url: string
): Promise<OpenAPIPreviewResponse> {
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/sources/import/preview-url`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  });
  return handleResponse<OpenAPIPreviewResponse>(res);
}

export async function importOpenAPIURLSource(
  workspaceId: string,
  url: string,
  options: ImportOpenAPISourceOptions = {}
): Promise<APISourceItem> {
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/sources/import-url`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, ...options }),
  });
  return handleResponse<APISourceItem>(res);
}

export async function fetchEndpointRules(endpointId: string): Promise<EndpointRuleItem[]> {
  const res = await apiFetch(`${BASE_URL}/endpoints/${endpointId}/rules`);
  return handleResponse<EndpointRuleItem[]>(res);
}

export async function createEndpointRule(
  endpointId: string,
  payload: CreateEndpointRulePayload
): Promise<EndpointRuleItem> {
  const res = await apiFetch(`${BASE_URL}/endpoints/${endpointId}/rules`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<EndpointRuleItem>(res);
}

export async function deleteEndpointRule(
  endpointId: string,
  mappingId: string
): Promise<{ status: string; mapping_id: string; source_path: string }> {
  const res = await apiFetch(`${BASE_URL}/endpoints/${endpointId}/rules/${mappingId}`, {
    method: "DELETE",
  });
  return handleResponse<{ status: string; mapping_id: string; source_path: string }>(res);
}

export async function testEndpointRule(
  endpointId: string,
  payload: TestEndpointRulePayload
): Promise<TestEndpointRuleResponse> {
  const res = await apiFetch(`${BASE_URL}/endpoints/${endpointId}/rules/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<TestEndpointRuleResponse>(res);
}

export async function fetchEndpointParameters(
  endpointId: string
): Promise<EndpointParameterItem[]> {
  const res = await apiFetch(`${BASE_URL}/endpoints/${endpointId}/parameters`);
  return handleResponse<EndpointParameterItem[]>(res);
}

export async function discoverEndpointPaths(
  endpointId: string,
  parameters: Record<string, unknown> = {},
  jsonBody?: Record<string, unknown>
): Promise<EndpointDiscoverPathsResponse> {
  const res = await apiFetch(`${BASE_URL}/endpoints/${endpointId}/discover-paths`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ parameters, json_body: jsonBody }),
  });
  return handleResponse<EndpointDiscoverPathsResponse>(res);
}

export async function fetchMonitorStatus(workspaceId?: string): Promise<MonitorStatusResponse> {
  const url = workspaceId
    ? `${BASE_URL}/monitor/status?workspace_id=${encodeURIComponent(workspaceId)}`
    : `${BASE_URL}/monitor/status`;
  const res = await apiFetch(url);
  return handleResponse<MonitorStatusResponse>(res);
}

export async function clearMonitorAlerts(
  workspaceId?: string
): Promise<{ status: string; cleared_count: number }> {
  const url = workspaceId
    ? `${BASE_URL}/monitor/alerts/clear?workspace_id=${encodeURIComponent(workspaceId)}`
    : `${BASE_URL}/monitor/alerts/clear`;
  const res = await apiFetch(url, { method: "POST" });
  return handleResponse<{ status: string; cleared_count: number }>(res);
}

export async function checkMonitorRuleNow(
  metricKey: string,
  ruleId: string
): Promise<Record<string, unknown>> {
  const res = await apiFetch(
    `${BASE_URL}/monitor/rules/${encodeURIComponent(metricKey)}/${encodeURIComponent(ruleId)}/check-now`,
    { method: "POST" }
  );
  return handleResponse<Record<string, unknown>>(res);
}

export async function updateMonitorRule(
  metricKey: string,
  ruleId: string,
  payload: {
    monitor_enabled?: boolean;
    monitor_interval_seconds?: number;
    monitor_parameters?: Record<string, unknown>;
  }
): Promise<Record<string, unknown>> {
  const res = await apiFetch(
    `${BASE_URL}/monitor/rules/${encodeURIComponent(metricKey)}/${encodeURIComponent(ruleId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
  return handleResponse<Record<string, unknown>>(res);
}

export async function fetchWorkspaceMeasurementMetrics(
  workspaceId: string
): Promise<MeasurementMetricSummary[]> {
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/measurements/metrics`);
  return handleResponse<MeasurementMetricSummary[]>(res);
}

export async function fetchWorkspaceMeasurements(
  workspaceId: string,
  options?: { metricKey?: string; entityKey?: string; hours?: number; limit?: number }
): Promise<MeasurementPoint[]> {
  const params = new URLSearchParams();
  if (options?.metricKey) params.set("metric_key", options.metricKey);
  if (options?.entityKey) params.set("entity_key", options.entityKey);
  if (options?.hours !== undefined) params.set("hours", String(options.hours));
  if (options?.limit !== undefined) params.set("limit", String(options.limit));
  const qs = params.toString();
  const url = qs
    ? `${BASE_URL}/workspaces/${workspaceId}/measurements?${qs}`
    : `${BASE_URL}/workspaces/${workspaceId}/measurements`;
  const res = await apiFetch(url);
  return handleResponse<MeasurementPoint[]>(res);
}

export async function testWorkspaceLLM(
  workspaceId: string,
  payload: LLMConfigPayload
): Promise<LLMTestResponse> {
  const res = await apiFetch(`${BASE_URL}/workspaces/${workspaceId}/llm/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<LLMTestResponse>(res);
}




