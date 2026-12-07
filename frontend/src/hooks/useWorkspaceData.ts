import { useState, useEffect, useCallback } from "react";
import { TabType } from "../components/layout/Navbar";
import {
  HealthStatus,
  WorkspaceItem,
  EndpointItem,
  APISourceItem,
} from "../types/workspace";
import {
  SafetyRule,
  AuditEventItem,
  AgentRunItem,
  MonitorStatusResponse,
} from "../types/rules";
import {
  fetchHealth,
  fetchWorkspaces,
  fetchWorkspaceEndpoints,
  fetchWorkspaceSources,
  fetchSafetyRules,
  fetchMonitorStatus,
  fetchAuditEvents,
  fetchAgentRuns,
} from "../api/client";

export function useWorkspaceData(activeTab: TabType, isAuthenticated: boolean) {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [isRefreshingHealth, setIsRefreshingHealth] = useState(false);
  const [workspaces, setWorkspaces] = useState<WorkspaceItem[]>([]);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState<string>("");
  const [endpoints, setEndpoints] = useState<EndpointItem[]>([]);
  const [apiSources, setApiSources] = useState<APISourceItem[]>([]);
  const [safetyRules, setSafetyRules] = useState<SafetyRule[]>([]);
  const [monitorStatus, setMonitorStatus] = useState<MonitorStatusResponse | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);
  const [agentRuns, setAgentRuns] = useState<AgentRunItem[]>([]);
  const [isRefreshingAudit, setIsRefreshingAudit] = useState(false);
  const [isLoading, setIsLoading] = useState(true);

  const loadSourcesData = useCallback(async (wsId: string) => {
    if (!wsId) return;
    try {
      const data = await fetchWorkspaceSources(wsId);
      setApiSources(data);
    } catch (err) {
      console.error("Sources fetch failed:", err);
      setApiSources([]);
    }
  }, []);

  const loadAuditData = useCallback(
    async (wsIdOverride?: string) => {
      const wsId = wsIdOverride ?? selectedWorkspaceId;
      setIsRefreshingAudit(true);
      try {
        const [eventsData, runsData] = await Promise.all([
          fetchAuditEvents(undefined, wsId || undefined).catch(() => []),
          fetchAgentRuns(wsId || undefined).catch(() => []),
        ]);
        setAuditEvents(eventsData);
        setAgentRuns(runsData);
      } catch (err) {
        console.error("Audit data fetch failed:", err);
      } finally {
        setIsRefreshingAudit(false);
      }
    },
    [selectedWorkspaceId]
  );

  const refreshHealth = useCallback(async () => {
    setIsRefreshingHealth(true);
    try {
      const data = await fetchHealth();
      setHealth(data);
    } catch (err) {
      console.error("Health fetch error:", err);
    } finally {
      setIsRefreshingHealth(false);
    }
  }, []);

  // Initial platform bootstrap
  useEffect(() => {
    if (!isAuthenticated) {
      setWorkspaces([]);
      setSelectedWorkspaceId("");
      setEndpoints([]);
      setApiSources([]);
      setSafetyRules([]);
      setMonitorStatus(null);
      setAuditEvents([]);
      setAgentRuns([]);
      setIsLoading(false);
      return;
    }

    let isMounted = true;

    async function initializePlatform() {
      setIsLoading(true);
      try {
        const [healthData, workspacesData] = await Promise.all([
          fetchHealth().catch(() => null),
          fetchWorkspaces().catch(() => []),
        ]);

        if (!isMounted) return;

        if (healthData) setHealth(healthData);
        if (workspacesData && workspacesData.length > 0) {
          setWorkspaces(workspacesData);
          const firstId = workspacesData[0].id;
          setSelectedWorkspaceId(firstId);
          fetchSafetyRules(firstId).then((r) => isMounted && setSafetyRules(r)).catch(() => {});
          loadAuditData(firstId);
        } else {
          setWorkspaces([]);
          setSelectedWorkspaceId("");
          fetchSafetyRules().then((r) => isMounted && setSafetyRules(r)).catch(() => {});
          loadAuditData();
        }
      } catch (error) {
        console.error("Platform initialization failed:", error);
      } finally {
        if (isMounted) setIsLoading(false);
      }
    }

    initializePlatform();
    return () => {
      isMounted = false;
    };
  }, [isAuthenticated]);

  // Reload workspace-scoped endpoints, sources, rules, and audit when workspace changes
  useEffect(() => {
    if (!isAuthenticated || !selectedWorkspaceId) {
      setEndpoints([]);
      setApiSources([]);
      return;
    }

    let isMounted = true;
    fetchWorkspaceEndpoints(selectedWorkspaceId)
      .then((data) => {
        if (isMounted) setEndpoints(data);
      })
      .catch((err) => {
        console.error("Endpoints fetch failed:", err);
        if (isMounted) setEndpoints([]);
      });

    loadSourcesData(selectedWorkspaceId);
    fetchSafetyRules(selectedWorkspaceId)
      .then((data) => {
        if (isMounted) setSafetyRules(data);
      })
      .catch(() => {});
    loadAuditData(selectedWorkspaceId);

    return () => {
      isMounted = false;
    };
  }, [isAuthenticated, selectedWorkspaceId, loadSourcesData, loadAuditData]);

  // Refresh audit & rules when switching to audit tab
  useEffect(() => {
    if (!isAuthenticated) return;
    if (activeTab === "audit") {
      loadAuditData();
      fetchSafetyRules(selectedWorkspaceId || undefined).then(setSafetyRules).catch(() => {});
      if (selectedWorkspaceId) {
        fetchMonitorStatus(selectedWorkspaceId).then(setMonitorStatus).catch(() => {});
      }
    }
  }, [isAuthenticated, activeTab, loadAuditData, selectedWorkspaceId]);

  // Poll background scheduled rule monitor status every 10s scoped to the active workspace
  useEffect(() => {
    if (!isAuthenticated || !selectedWorkspaceId) {
      setMonitorStatus(null);
      return;
    }
    let active = true;
    const poll = () => {
      fetchMonitorStatus(selectedWorkspaceId)
        .then((st) => {
          if (active) setMonitorStatus(st);
        })
        .catch(() => {});
    };
    poll();
    const timer = setInterval(poll, 10000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [isAuthenticated, selectedWorkspaceId]);

  return {
    health,
    isRefreshingHealth,
    refreshHealth,
    workspaces,
    setWorkspaces,
    selectedWorkspaceId,
    setSelectedWorkspaceId,
    endpoints,
    setEndpoints,
    apiSources,
    setApiSources,
    loadSourcesData,
    safetyRules,
    setSafetyRules,
    monitorStatus,
    setMonitorStatus,
    auditEvents,
    agentRuns,
    isRefreshingAudit,
    loadAuditData,
    isLoading,
  };
}
