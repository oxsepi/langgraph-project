import { useState, useEffect, useCallback, useRef } from "react";
import { Header } from "./components/layout/Header";
import { Navbar, TabType } from "./components/layout/Navbar";
import { PromptConsole } from "./components/operation/PromptConsole";
import { SafetyAlertBanner } from "./components/operation/SafetyAlertBanner";
import {
  LiveExecutionStepper,
  ExecutionTraceStep,
} from "./components/operation/LiveExecutionStepper";
import { FinalResponseCard } from "./components/operation/FinalResponseCard";
import { EndpointCard } from "./components/registry/EndpointCard";
import { AddEndpointModal } from "./components/registry/AddEndpointModal";
import { AuditTable } from "./components/audit/AuditTable";
import {
  HealthStatus,
  WorkspaceItem,
  EndpointItem,
  CreateEndpointPayload,
} from "./types/workspace";
import { SafetyRule, SafetyAlert, AuditEventItem, AgentRunItem } from "./types/rules";
import { AgentStreamEvent } from "./types/agent";
import {
  fetchHealth,
  fetchWorkspaces,
  fetchWorkspaceEndpoints,
  fetchSafetyRules,
  createWorkspaceEndpoint,
  fetchAuditEvents,
  fetchAgentRuns,
} from "./api/client";
import { streamAgentQuery } from "./api/stream";
import { Terminal, Layers, ShieldCheck, Database, Info, Plus } from "lucide-react";

export default function App(): JSX.Element {
  const [activeTab, setActiveTab] = useState<TabType>("operation");
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [isRefreshingHealth, setIsRefreshingHealth] = useState(false);
  const [workspaces, setWorkspaces] = useState<WorkspaceItem[]>([]);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState<string>("");
  const [endpoints, setEndpoints] = useState<EndpointItem[]>([]);
  const [safetyRules, setSafetyRules] = useState<SafetyRule[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);
  const [agentRuns, setAgentRuns] = useState<AgentRunItem[]>([]);
  const [isRefreshingAudit, setIsRefreshingAudit] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);

  // Load audit trail events and runs
  const loadAuditData = useCallback(async () => {
    setIsRefreshingAudit(true);
    try {
      const [eventsData, runsData] = await Promise.all([
        fetchAuditEvents().catch(() => []),
        fetchAgentRuns().catch(() => []),
      ]);
      setAuditEvents(eventsData);
      setAgentRuns(runsData);
    } catch (err) {
      console.error("Audit data fetch failed:", err);
    } finally {
      setIsRefreshingAudit(false);
    }
  }, []);

  // Operational State for Mission Deck
  const [prompt, setPrompt] = useState(
    "Find coordinates of Ilam and fetch its live weather."
  );
  const [isStreaming, setIsStreaming] = useState(false);
  const [executionSteps, setExecutionSteps] = useState<ExecutionTraceStep[]>([]);
  const [finalResponse, setFinalResponse] = useState<string>("");
  const [alerts, setAlerts] = useState<SafetyAlert[]>([]);
  const [hasCriticalViolation, setHasCriticalViolation] = useState(false);

  const abortControllerRef = useRef<AbortController | null>(null);

  // Fetch telemetry and health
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

  // Initial load
  useEffect(() => {
    let isMounted = true;

    async function initializePlatform() {
      setIsLoading(true);
      try {
        const [healthData, workspacesData, rulesData] = await Promise.all([
          fetchHealth().catch(() => null),
          fetchWorkspaces().catch(() => []),
          fetchSafetyRules().catch(() => []),
        ]);

        if (!isMounted) return;

        if (healthData) setHealth(healthData);
        if (workspacesData && workspacesData.length > 0) {
          setWorkspaces(workspacesData);
          setSelectedWorkspaceId(workspacesData[0].id);
        }
        if (rulesData) setSafetyRules(rulesData);
        loadAuditData();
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
  }, [loadAuditData]);

  // Fetch audit data on tab switch
  useEffect(() => {
    if (activeTab === "audit") {
      loadAuditData();
    }
  }, [activeTab, loadAuditData]);


  // Fetch endpoints whenever workspace changes
  useEffect(() => {
    if (!selectedWorkspaceId) {
      setEndpoints([]);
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

    return () => {
      isMounted = false;
    };
  }, [selectedWorkspaceId]);

  // Execute Agent Query via Server-Sent Events (SSE)
  const handleExecuteQuery = async () => {
    if (!prompt.trim() || !selectedWorkspaceId || isStreaming) return;

    // Reset previous execution state
    setExecutionSteps([]);
    setFinalResponse("");
    setAlerts([]);
    setHasCriticalViolation(false);
    setIsStreaming(true);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    let stepCounter = 1;

    try {
      await streamAgentQuery(
        { prompt, workspace_id: selectedWorkspaceId },
        {
          onEvent: (event: AgentStreamEvent) => {
            const now = new Date().toLocaleTimeString();

            if (event.event === "start") {
              setExecutionSteps((prev) => [
                ...prev,
                {
                  id: `step-${Date.now()}-${stepCounter}`,
                  index: stepCounter++,
                  type: "start",
                  title: "Mission Initialized",
                  detail: `Prompt dispatched: "${event.prompt}"`,
                  timestamp: now,
                },
              ]);
            } else if (event.event === "tool_call") {
              setExecutionSteps((prev) => [
                ...prev,
                {
                  id: `step-${Date.now()}-${stepCounter}`,
                  index: stepCounter++,
                  type: "tool_call",
                  title: `Tool Invocated: ${event.tool}`,
                  toolName: event.tool,
                  args: event.args,
                  timestamp: now,
                },
              ]);
            } else if (event.event === "tool_result") {
              if (event.alerts && event.alerts.length > 0) {
                setAlerts((prev) => [...prev, ...event.alerts]);
              }
              if (event.has_critical_violation) {
                setHasCriticalViolation(true);
              }

              setExecutionSteps((prev) => [
                ...prev,
                {
                  id: `step-${Date.now()}-${stepCounter}`,
                  index: stepCounter++,
                  type: "tool_result",
                  title: `Result Received: ${event.tool_name || "Tool"}`,
                  toolName: event.tool_name || undefined,
                  output: event.tool_output,
                  alerts: event.alerts,
                  hasCriticalViolation: event.has_critical_violation,
                  timestamp: now,
                },
              ]);
            } else if (event.event === "ai_message") {
              setFinalResponse(event.content);
              setExecutionSteps((prev) => [
                ...prev,
                {
                  id: `step-${Date.now()}-${stepCounter}`,
                  index: stepCounter++,
                  type: "ai_thought",
                  title: "Model Synthesis / Reasoning",
                  detail: event.content,
                  timestamp: now,
                },
              ]);
            } else if (event.event === "completed") {
              setExecutionSteps((prev) => [
                ...prev,
                {
                  id: `step-${Date.now()}-${stepCounter}`,
                  index: stepCounter++,
                  type: "completed",
                  title: "Execution Completed",
                  detail: "All graph cycles and tools resolved successfully.",
                  timestamp: now,
                },
              ]);
            } else if (event.event === "error") {
              setExecutionSteps((prev) => [
                ...prev,
                {
                  id: `step-${Date.now()}-${stepCounter}`,
                  index: stepCounter++,
                  type: "error",
                  title: "Execution Error",
                  detail: event.message,
                  timestamp: now,
                },
              ]);
            }
          },
          onError: (err) => {
            console.error("Stream execution error:", err);
            setExecutionSteps((prev) => [
              ...prev,
              {
                id: `step-${Date.now()}-${stepCounter}`,
                index: stepCounter++,
                type: "error",
                title: "Transport / Network Error",
                detail: err.message,
                timestamp: new Date().toLocaleTimeString(),
              },
            ]);
            setIsStreaming(false);
          },
          onFinish: () => {
            setIsStreaming(false);
            refreshHealth();
          },
        },
        controller.signal
      );
    } catch (err) {
      console.error("Streaming trigger error:", err);
      setIsStreaming(false);
    }
  };

  const handleAbortStream = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setIsStreaming(false);
  };

  const handleCreateEndpoint = async (payload: CreateEndpointPayload) => {
    if (!selectedWorkspaceId) return;
    const newEp = await createWorkspaceEndpoint(selectedWorkspaceId, payload);
    setEndpoints((prev) => [...prev, newEp]);
  };

  const activeWorkspace = workspaces.find((w) => w.id === selectedWorkspaceId);

  return (
    <div className="min-h-screen bg-surface-base text-gray-100 flex flex-col font-sans selection:bg-brand-600 selection:text-white">
      {/* Platform Header */}
      <Header
        health={health}
        workspaces={workspaces}
        selectedWorkspaceId={selectedWorkspaceId}
        onSelectWorkspace={setSelectedWorkspaceId}
        onRefreshHealth={refreshHealth}
        isRefreshingHealth={isRefreshingHealth}
      />

      {/* Navigation Bar */}
      <Navbar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        activeEndpointCount={endpoints.length}
        activeRuleCount={safetyRules.length}
      />

      {/* Main Content Workspace Deck */}
      <main className="flex-1 p-6 max-w-7xl mx-auto w-full flex flex-col">
        {isLoading ? (
          <div className="flex-1 flex items-center justify-center">
            <div className="tactile-convex p-8 rounded-2xl flex items-center space-x-4 border border-surface-border">
              <div className="w-5 h-5 rounded-full border-2 border-brand-500 border-t-transparent animate-spin" />
              <span className="text-sm font-mono text-gray-400">
                Connecting to Agentic Gateway & Telemetry...
              </span>
            </div>
          </div>
        ) : (
          <div className="flex-1 flex flex-col space-y-6">
            {/* Mission Operations Deck */}
            {activeTab === "operation" && (
              <div className="flex-1 flex flex-col space-y-6">
                {/* 1. Tactical Status & Workspace Meta */}
                <div className="tactile-convex p-4 rounded-xl border border-surface-border flex items-center justify-between">
                  <div className="flex items-center space-x-3">
                    <div className="w-8 h-8 rounded-lg tactile-concave flex items-center justify-center text-brand-400 border border-brand-500/20">
                      <Terminal className="w-4 h-4" />
                    </div>
                    <div>
                      <h2 className="text-xs font-bold text-white font-mono tracking-wide uppercase">
                        OPERATIONS MISSION DECK
                      </h2>
                      <p className="text-[11px] text-gray-400 font-mono">
                        Active Workspace:{" "}
                        <span className="text-brand-300 font-semibold">
                          {activeWorkspace?.name || "None"}
                        </span>{" "}
                        • {endpoints.length} Dynamic Tools Mounted
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center space-x-3 text-xs font-mono">
                    <span className="px-3 py-1 rounded-md tactile-concave-sm text-gray-400 border border-surface-border">
                      Slug: {activeWorkspace?.slug || "N/A"}
                    </span>
                    <span className="px-3 py-1 rounded-md tactile-concave-sm text-emerald-400 border border-surface-border flex items-center space-x-1.5">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse"></span>
                      <span>GRAPH READY</span>
                    </span>
                  </div>
                </div>

                {/* 2. Safety Alert Banner */}
                <SafetyAlertBanner
                  alerts={alerts}
                  hasCriticalViolation={hasCriticalViolation}
                />

                {/* 3. Prompt Directive Console */}
                <PromptConsole
                  prompt={prompt}
                  onChangePrompt={setPrompt}
                  onSubmit={handleExecuteQuery}
                  onAbort={handleAbortStream}
                  isStreaming={isStreaming}
                  disabled={!selectedWorkspaceId}
                />

                {/* 4. Live Execution Stepper (ReAct Graph Trace) */}
                <LiveExecutionStepper
                  steps={executionSteps}
                  isStreaming={isStreaming}
                />

                {/* 5. Final Answer / Response Card */}
                <FinalResponseCard
                  response={finalResponse}
                  isStreaming={isStreaming}
                  hasAlerts={alerts.length > 0}
                />
              </div>
            )}

            {/* API Registry Deck */}
            {activeTab === "registry" && (
              <div className="flex-1 flex flex-col space-y-4">
                <div className="tactile-convex p-5 rounded-xl border border-surface-border flex items-center justify-between">
                  <div className="flex items-center space-x-3">
                    <div className="w-9 h-9 rounded-lg tactile-concave flex items-center justify-center text-brand-400 border border-brand-500/20">
                      <Layers className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-sm font-bold text-white font-mono tracking-wide">
                        DYNAMIC API & TOOL REGISTRY
                      </h2>
                      <p className="text-xs text-gray-400 font-mono">
                        Workspace: <span className="text-brand-300 font-semibold">{activeWorkspace?.name}</span> • {endpoints.length} Registered Endpoints
                      </p>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => setIsAddModalOpen(true)}
                    className="tactile-btn flex items-center space-x-2 px-4 py-2 rounded-lg text-xs font-mono font-bold text-brand-300 border border-brand-500/40 hover:text-white cursor-pointer transition-all"
                  >
                    <Plus className="w-4 h-4 text-brand-400" />
                    <span>REGISTER TOOL</span>
                  </button>
                </div>

                {endpoints.length === 0 ? (
                  <div className="tactile-concave rounded-xl border border-surface-border p-8 flex flex-col items-center justify-center text-center text-gray-500 font-mono">
                    <p className="text-xs mb-2">No API endpoints registered in this workspace yet.</p>
                    <button
                      type="button"
                      onClick={() => setIsAddModalOpen(true)}
                      className="tactile-btn px-4 py-1.5 rounded-lg text-xs text-brand-400 border border-surface-border"
                    >
                      Add First Endpoint
                    </button>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {endpoints.map((ep) => (
                      <EndpointCard key={ep.id} endpoint={ep} />
                    ))}
                  </div>
                )}

                <AddEndpointModal
                  isOpen={isAddModalOpen}
                  onClose={() => setIsAddModalOpen(false)}
                  onSubmit={handleCreateEndpoint}
                  workspaceName={activeWorkspace?.name || "Workspace"}
                />
              </div>
            )}

            {/* Safety & Governance Deck */}
            {activeTab === "audit" && (
              <div className="flex-1 flex flex-col space-y-6">
                {/* Header Banner */}
                <div className="tactile-convex p-5 rounded-xl border border-surface-border flex items-center justify-between">
                  <div className="flex items-center space-x-3">
                    <div className="w-9 h-9 rounded-lg tactile-concave flex items-center justify-center text-emerald-400 border border-emerald-500/20">
                      <ShieldCheck className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-sm font-bold text-white font-mono tracking-wide uppercase">
                        SAFETY RULES & AUDIT GOVERNANCE
                      </h2>
                      <p className="text-xs text-gray-400 font-mono">
                        Declarative Guard Policies & Permanent PostgreSQL Audit Trail
                      </p>
                    </div>
                  </div>

                  <span className="text-xs font-mono px-3 py-1 rounded-md tactile-concave-sm text-gray-400 border border-surface-border">
                    {safetyRules.length} Active Rules • {auditEvents.length} Logged Events
                  </span>
                </div>

                {/* Declarative Rules Grid */}
                <div>
                  <h3 className="text-xs font-bold text-gray-400 uppercase tracking-wider font-mono mb-3">
                    Active Declarative Data Guard Rules
                  </h3>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {safetyRules.map((rule) => (
                      <div
                        key={rule.rule_id}
                        className="tactile-convex p-4 rounded-xl border border-surface-border"
                      >
                        <div className="flex items-center justify-between mb-2">
                          <span className="text-xs font-mono font-bold text-brand-300">
                            {rule.rule_id}
                          </span>
                          <span
                            className={`text-[10px] font-mono px-2 py-0.5 rounded font-bold ${
                              rule.severity === "CRITICAL"
                                ? "bg-red-500/10 text-red-400 border border-red-500/30 glow-red"
                                : "bg-amber-500/10 text-amber-400 border border-amber-500/30"
                            }`}
                          >
                            {rule.severity}
                          </span>
                        </div>
                        <p className="text-xs font-mono text-gray-300 mb-2">{rule.message}</p>
                        <div className="p-2 rounded bg-surface-base border border-surface-border text-[11px] font-mono text-gray-400 flex items-center justify-between">
                          <span>Metric: {rule.metric}</span>
                          <span>
                            Condition: {rule.operator} {String(rule.threshold)}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Audit & Runs Observability Table */}
                <div>
                  <h3 className="text-xs font-bold text-gray-400 uppercase tracking-wider font-mono mb-3">
                    Observability & Immutable Logs
                  </h3>
                  <AuditTable
                    auditEvents={auditEvents}
                    agentRuns={agentRuns}
                    onRefresh={loadAuditData}
                    isRefreshing={isRefreshingAudit}
                  />
                </div>
              </div>
            )}
          </div>
        )}
      </main>

      {/* Tactical Status Footer */}
      <footer className="h-10 border-t border-surface-border px-6 flex items-center justify-between text-[11px] font-mono text-gray-500 bg-surface-base">
        <div className="flex items-center space-x-4">
          <div className="flex items-center space-x-1.5">
            <Database className="w-3.5 h-3.5 text-gray-400" />
            <span>DB: langgraph_migration_db</span>
          </div>
          <span>•</span>
          <div className="flex items-center space-x-1.5">
            <Info className="w-3.5 h-3.5 text-gray-400" />
            <span>Workspace ID: {selectedWorkspaceId || "None"}</span>
          </div>
        </div>
        <div className="flex items-center space-x-2">
          <span>LANGGRAPH REACTIVE SUPERVISOR</span>
          <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
        </div>
      </footer>
    </div>
  );
}
