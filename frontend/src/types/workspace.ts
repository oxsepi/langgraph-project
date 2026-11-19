export interface WorkspaceItem {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  status: "active" | "suspended" | "archived" | string;
}

export interface EndpointItem {
  id: string;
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
