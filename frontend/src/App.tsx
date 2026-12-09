import React, { Suspense, useState, useCallback, useRef, useEffect } from "react";
import { flushSync } from "react-dom";
import { Header } from "./components/layout/Header";
import { LoginScreen } from "./components/auth/LoginScreen";
import {
  AuthUser,
  clearAuthSession,
  getAuthToken,
  getStoredAuthUser,
  onUnauthorized,
} from "./api/authStorage";
import { Navbar, TabType } from "./components/layout/Navbar";
import { PromptConsole } from "./components/operation/PromptConsole";
import { SafetyAlertBanner } from "./components/operation/SafetyAlertBanner";
import {
  LiveExecutionStepper,
  ExecutionGraphNode,
} from "./components/operation/LiveExecutionStepper";
import { FinalResponseCard } from "./components/operation/FinalResponseCard";
import { AgentPersonaCard } from "./components/operation/AgentPersonaCard";
import { APISourceCard } from "./components/registry/APISourceCard";
import { AuditTable } from "./components/audit/AuditTable";
import { MetricHistoryPanel } from "./components/audit/MetricHistoryPanel";
import { useWorkspaceData } from "./hooks/useWorkspaceData";
import {
  EndpointItem,
  CreateEndpointPayload,
  UpdateEndpointPayload,
  CreateEndpointRulePayload,
  APISourceItem,
  CreateAPISourcePayload,
  ImportOpenAPISourceOptions,
  LLMConfigPayload,
} from "./types/workspace";
import { SafetyAlert } from "./types/rules";
import { AgentStreamEvent, PlanItem } from "./types/agent";
import {
  fetchWorkspaceEndpoints,
  fetchSafetyRules,
  deleteSafetyRule,
  createEndpointRule,
  fetchMonitorStatus,
  clearMonitorAlerts,
  checkMonitorRuleNow,
  updateMonitorRule,
  createWorkspaceEndpoint,
  createSourceEndpoint,
  createWorkspaceSource,
  previewOpenAPISourceImport,
  importOpenAPISource,
  previewOpenAPIURLImport,
  importOpenAPIURLSource,
  deleteAPISource,
  deleteEndpoint,
  updateEndpoint,
  updateWorkspace,
  testWorkspaceLLM,
  fetchCurrentUser,
  createWorkspace,
} from "./api/client";
import { streamAgentQuery } from "./api/stream";
import { Terminal, Layers, ShieldCheck, Database, Info, Server, Key, Upload, Trash2, Clock, Play, Pause, X, Cpu } from "lucide-react";

const LLMSettingsModal = React.lazy(() =>
  import("./components/operation/LLMSettingsModal").then((m) => ({ default: m.LLMSettingsModal }))
);
const UsersAdminModal = React.lazy(() =>
  import("./components/auth/UsersAdminModal").then((m) => ({ default: m.UsersAdminModal }))
);

const AddEndpointModal = React.lazy(() =>
  import("./components/registry/AddEndpointModal").then((m) => ({ default: m.AddEndpointModal }))
);
const EditEndpointModal = React.lazy(() =>
  import("./components/registry/EditEndpointModal").then((m) => ({ default: m.EditEndpointModal }))
);
const RegisterSourceModal = React.lazy(() =>
  import("./components/registry/RegisterSourceModal").then((m) => ({ default: m.RegisterSourceModal }))
);
const ImportOpenAPIModal = React.lazy(() =>
  import("./components/registry/ImportOpenAPIModal").then((m) => ({ default: m.ImportOpenAPIModal }))
);
const EndpointRulesModal = React.lazy(() =>
  import("./components/registry/EndpointRulesModal").then((m) => ({ default: m.EndpointRulesModal }))
);

export default function App(): JSX.Element {
  const [authUser, setAuthUser] = useState<AuthUser | null>(() => getStoredAuthUser());
  const [isCheckingAuth, setIsCheckingAuth] = useState<boolean>(() => Boolean(getAuthToken()));
  const [isCreateWorkspaceModalOpen, setIsCreateWorkspaceModalOpen] = useState(false);
  const [isUsersAdminModalOpen, setIsUsersAdminModalOpen] = useState(false);
  const [newWorkspaceName, setNewWorkspaceName] = useState("");
  const [newWorkspaceDesc, setNewWorkspaceDesc] = useState("");
  const [isCreatingWorkspace, setIsCreatingWorkspace] = useState(false);

  useEffect(() => {
    const unsubscribe = onUnauthorized(() => {
      setAuthUser(null);
      setIsCheckingAuth(false);
    });

    const token = getAuthToken();
    if (!token) {
      setAuthUser(null);
      setIsCheckingAuth(false);
      return unsubscribe;
    }

    let mounted = true;
    fetchCurrentUser()
      .then((user) => {
        if (mounted) {
          setAuthUser(user);
          setIsCheckingAuth(false);
        }
      })
      .catch(() => {
        clearAuthSession();
        if (mounted) {
          setAuthUser(null);
          setIsCheckingAuth(false);
        }
      });

    return () => {
      mounted = false;
      unsubscribe();
    };
  }, []);

  const [activeTab, setActiveTab] = useState<TabType>("operation");
  const {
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
  } = useWorkspaceData(activeTab, Boolean(authUser));

  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [targetAddEndpointSource, setTargetAddEndpointSource] = useState<APISourceItem | null>(null);
  const [isRegisterSourceModalOpen, setIsRegisterSourceModalOpen] = useState(false);
  const [isImportModalOpen, setIsImportModalOpen] = useState(false);
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [editingEndpoint, setEditingEndpoint] = useState<EndpointItem | null>(null);
  const [rulesEndpoint, setRulesEndpoint] = useState<EndpointItem | null>(null);
  const [isLLMModalOpen, setIsLLMModalOpen] = useState(false);

  const handleSaveLLMConfig = async (llmConfig: LLMConfigPayload) => {
    if (!selectedWorkspaceId) return;
    const updated = await updateWorkspace(selectedWorkspaceId, { llm_config: llmConfig });
    setWorkspaces((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
    loadAuditData();
  };

  // Operational State for Mission Deck
  const [prompt, setPrompt] = useState(
    "Find coordinates of Ilam and fetch its live weather."
  );
  const [enableChart, setEnableChart] = useState(false);
  const [enableRuleProposal, setEnableRuleProposal] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const [executionSteps, setExecutionSteps] = useState<ExecutionGraphNode[]>([]);
  const [missionPlan, setMissionPlan] = useState<PlanItem[]>([]);
  const [finalResponse, setFinalResponse] = useState<string>("");
  const [alerts, setAlerts] = useState<SafetyAlert[]>([]);
  const [hasCriticalViolation, setHasCriticalViolation] = useState(false);
  const [sessionId, setSessionId] = useState<string>(() => {
    const saved = localStorage.getItem("active_agent_session_id");
    if (saved) return saved;
    const fresh = crypto.randomUUID();
    localStorage.setItem("active_agent_session_id", fresh);
    return fresh;
  });

  const handleResetSession = useCallback(() => {
    const fresh = crypto.randomUUID();
    localStorage.setItem("active_agent_session_id", fresh);
    setSessionId(fresh);
    setExecutionSteps([]);
    setMissionPlan([]);
    setFinalResponse("");
    setAlerts([]);
    setHasCriticalViolation(false);
  }, []);

  const abortControllerRef = useRef<AbortController | null>(null);

  // Handle register source and endpoints
  const handleCreateSource = async (payload: CreateAPISourcePayload) => {
    if (!selectedWorkspaceId) return;
    await createWorkspaceSource(selectedWorkspaceId, payload);
    await Promise.all([
      loadSourcesData(selectedWorkspaceId),
      fetchWorkspaceEndpoints(selectedWorkspaceId).then(setEndpoints),
      fetchSafetyRules().then(setSafetyRules),
      loadAuditData(),
    ]);
  };

  // Execute Agent Query via Server-Sent Events (SSE)
  const handleExecuteQuery = async () => {
    if (!prompt.trim() || !selectedWorkspaceId || isStreaming) return;

    // Keep the canvas mounted. An empty step list swaps the graph for a
    // placeholder, so the run looks frozen until the response finally arrives.
    const dispatchedAt = new Date().toLocaleTimeString();
    setExecutionSteps([
      {
        id: `step-dispatch-${Date.now()}`,
        index: 1,
        type: "start",
        status: "running",
        title: "Directive Input",
        subtitle: "Waiting for the graph...",
        detail: `Prompt dispatched: "${prompt}"`,
        timestamp: dispatchedAt,
        startedAtMs: performance.now(),
      },
    ]);
    setMissionPlan([]);
    setFinalResponse("");
    setAlerts([]);
    setHasCriticalViolation(false);
    setIsStreaming(true);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    let stepCounter = 2;

    try {
      await streamAgentQuery(
        {
          prompt,
          workspace_id: selectedWorkspaceId,
          session_id: sessionId,
          enable_chart: enableChart,
          enable_rule_proposal: enableRuleProposal,
        },
        {
          onEvent: (event: AgentStreamEvent) => {
            const now = new Date().toLocaleTimeString();
            const nowMs = performance.now();

            // flushSync forces each SSE event to trigger an immediate synchronous
            // re-render so every LangGraph stage updates live as it executes.
            flushSync(() => {
              if (event.event === "start") {
                // The prompt is already in the console. Drop the placeholder
                // as soon as the stream is alive so it is not a graph stage.
                setExecutionSteps((prev) => prev.filter((s) => s.type !== "start"));
              } else if (event.event === "context_loaded") {
                const summaryParts = [
                  `${event.tools_count} tools`,
                  `${event.memory_turns} mem turns`,
                  `${event.rules_count} rules`,
                ];
                setExecutionSteps((prev) => [
                  ...prev.filter((s) => s.type !== "start"),
                  {
                    id: `step-${Date.now()}-${stepCounter}`,
                    index: stepCounter++,
                    type: "context",
                    status: "completed",
                    title: "Context & Memory",
                    subtitle: summaryParts.join(" · "),
                    detail: JSON.stringify(
                      {
                        tools_count: event.tools_count,
                        tool_names: event.tool_names,
                        memory_turns: event.memory_turns,
                        has_summary: event.has_summary,
                        rules_count: event.rules_count,
                      },
                      null,
                      2
                    ),
                    timestamp: now,
                    startedAtMs: nowMs,
                  },
                ]);
              } else if (event.event === "node_started") {
                if (event.node === "planner") {
                  setExecutionSteps((prev) => [
                    ...prev,
                    {
                      id: `step-${Date.now()}-${stepCounter}`,
                      index: stepCounter++,
                      type: "plan",
                      status: "running",
                      title: event.title || "Mission Planner",
                      subtitle: "Decomposing prompt...",
                      detail: event.detail,
                      timestamp: now,
                      startedAtMs: nowMs,
                    },
                  ]);
                } else if (event.node === "agent" || event.node === "synthesizer") {
                  setExecutionSteps((prev) => [
                    ...prev,
                    {
                      id: `step-${Date.now()}-${stepCounter}`,
                      index: stepCounter++,
                      type: "agent",
                      status: "running",
                      title: event.title || (event.node === "synthesizer" ? "Response Synthesizer" : "Agent Reasoning"),
                      subtitle: event.stage === "synthesis" ? "Synthesizing..." : "Planning...",
                      detail: event.detail,
                      round: event.round,
                      timestamp: now,
                      startedAtMs: nowMs,
                    },
                  ]);
                } else if (event.node === "tools") {
                  const toolNames = (event.tools ?? []).filter((name): name is string => Boolean(name));
                  setExecutionSteps((prev) => {
                    const next = [...prev];
                    for (const name of toolNames) {
                      const alreadyThere = next.some(
                        (s) => s.type === "tool_call" && s.toolName === name && s.status === "running"
                      );
                      if (alreadyThere) continue;
                      next.push({
                        id: `step-${Date.now()}-${stepCounter}`,
                        index: stepCounter++,
                        type: "tool_call",
                        status: "running",
                        title: `Tool call: ${name}`,
                        toolName: name,
                        subtitle: "Waiting to dispatch...",
                        timestamp: now,
                        startedAtMs: nowMs,
                      });
                    }
                    return next;
                  });
                } else if (event.node === "process_and_guard") {
                  setExecutionSteps((prev) => [
                    ...prev,
                    {
                      id: `step-${Date.now()}-${stepCounter}`,
                      index: stepCounter++,
                      type: "guard",
                      status: "running",
                      title: event.title || "Safety & Data Guard",
                      subtitle: "Validating thresholds...",
                      detail: event.detail,
                      timestamp: now,
                      startedAtMs: nowMs,
                    },
                  ]);
                }
              } else if (event.event === "plan_created") {
                setMissionPlan(event.plan);
                const doneCount = event.plan.filter((p) => p.status === "completed").length;
                setExecutionSteps((prev) => {
                  const updated = prev.map((s) =>
                    s.type === "agent" && s.status === "running"
                      ? {
                          ...s,
                          status: "completed" as const,
                          subtitle: `Dispatched ${event.plan.length} task(s)`,
                          durationMs: s.startedAtMs !== undefined ? nowMs - s.startedAtMs : undefined,
                        }
                      : s
                  );
                  const existingPlanIdx = updated.findIndex((s) => s.type === "plan");
                  if (existingPlanIdx !== -1) {
                    const existing = updated[existingPlanIdx];
                    updated[existingPlanIdx] = {
                      ...existing,
                      status: "completed",
                      title: "Mission Plan",
                      subtitle: `${doneCount}/${event.plan.length} sub-task(s) completed`,
                      detail: `${event.plan.length} sub-tasks scheduled for execution.`,
                      plan: event.plan,
                      durationMs:
                        existing.durationMs ??
                        (existing.startedAtMs !== undefined ? nowMs - existing.startedAtMs : undefined),
                    };
                    return updated;
                  }
                  return [
                    ...updated,
                    {
                      id: `step-${Date.now()}-${stepCounter}`,
                      index: stepCounter++,
                      type: "plan",
                      status: "completed",
                      title: "Mission Plan",
                      subtitle: `${doneCount}/${event.plan.length} sub-task(s) completed`,
                      detail: `${event.plan.length} sub-tasks scheduled for execution.`,
                      plan: event.plan,
                      timestamp: now,
                      startedAtMs: nowMs,
                    },
                  ];
                });
              } else if (event.event === "tool_call") {
                setMissionPlan((prev) =>
                  prev.map((p) =>
                    p.tool === event.tool ? { ...p, status: "executing" as const } : p
                  )
                );
                setExecutionSteps((prev) => {
                  const updated = prev.map((s) =>
                    s.type === "agent" && s.status === "running"
                      ? {
                          ...s,
                          status: "completed" as const,
                          durationMs: s.startedAtMs !== undefined ? nowMs - s.startedAtMs : undefined,
                        }
                      : s
                  );
                  return [
                    ...updated,
                    {
                      id: `step-${Date.now()}-${stepCounter}`,
                      index: stepCounter++,
                      type: "tool_call",
                      status: "running",
                      title: `Tool call: ${event.tool}`,
                      toolName: event.tool,
                      args: event.args,
                      timestamp: now,
                      startedAtMs: nowMs,
                    },
                  ];
                });
              } else if (event.event === "tool_executing") {
                setExecutionSteps((prev) => {
                  const idx = prev.findIndex(
                    (s) =>
                      s.type === "tool_call" &&
                      s.toolName === event.tool &&
                      s.status === "running" &&
                      s.subtitle !== "Calling upstream API..."
                  );
                  if (idx >= 0) {
                    return prev.map((s, i) =>
                      i === idx
                        ? {
                            ...s,
                            subtitle: "Calling upstream API...",
                            args: s.args ?? event.args,
                            startedAtMs: nowMs,
                          }
                        : s
                    );
                  }
                  return [
                    ...prev,
                    {
                      id: `step-${Date.now()}-${stepCounter}`,
                      index: stepCounter++,
                      type: "tool_call",
                      status: "running",
                      title: `Tool call: ${event.tool}`,
                      toolName: event.tool,
                      subtitle: "Calling upstream API...",
                      args: event.args,
                      timestamp: now,
                      startedAtMs: nowMs,
                    },
                  ];
                });
              } else if (event.event === "tool_result") {
                if (event.alerts && event.alerts.length > 0) {
                  setAlerts((prev) => [...prev, ...event.alerts]);
                }
                if (event.has_critical_violation) {
                  setHasCriticalViolation(true);
                }
                setMissionPlan((prev) =>
                  prev.map((p) =>
                    p.tool === event.tool_name ? { ...p, status: "completed" as const } : p
                  )
                );
                setExecutionSteps((prev) => {
                  let callMatched = false;
                  const withCompletedCall = prev.map((s) => {
                    if (!callMatched && s.type === "tool_call" && s.toolName === event.tool_name && s.status === "running") {
                      callMatched = true;
                      return {
                        ...s,
                        status: "completed" as const,
                        subtitle: "Dispatched",
                        durationMs: s.startedAtMs !== undefined ? nowMs - s.startedAtMs : undefined,
                      };
                    }
                    return s;
                  });

                  const newResultNode: ExecutionGraphNode = {
                    id: `step-${Date.now()}-${stepCounter}`,
                    index: stepCounter++,
                    type: "tool_result",
                    status: event.has_critical_violation ? "error" : "completed",
                    title: `Tool result: ${event.tool_name || "Tool"}`,
                    toolName: event.tool_name || undefined,
                    output: event.tool_output,
                    alerts: event.alerts,
                    hasCriticalViolation: event.has_critical_violation,
                    timestamp: now,
                    startedAtMs: nowMs,
                  };

                  // Place tool_result before any trailing running guard node so the graph order stays Tools -> Results -> Guard
                  const lastIdx = withCompletedCall.length - 1;
                  if (lastIdx >= 0 && withCompletedCall[lastIdx].type === "guard" && withCompletedCall[lastIdx].status === "running") {
                    return [
                      ...withCompletedCall.slice(0, lastIdx),
                      newResultNode,
                      withCompletedCall[lastIdx],
                    ];
                  }
                  return [...withCompletedCall, newResultNode];
                });
              } else if (event.event === "guard_checked") {
                if (event.alerts && event.alerts.length > 0) {
                  setAlerts((prev) => [...prev, ...event.alerts]);
                }
                if (event.has_critical_violation) {
                  setHasCriticalViolation(true);
                }
                setExecutionSteps((prev) => {
                  const hasRunningGuard = prev.some((s) => s.type === "guard" && s.status === "running");
                  const alertCount = event.alerts?.length ?? 0;
                  const guardStatus = event.has_critical_violation ? ("error" as const) : ("completed" as const);
                  const guardSubtitle =
                    alertCount > 0
                      ? `${alertCount} violation(s) detected`
                      : `Passed (${event.rules_evaluated} rules)`;
                  const guardDetail =
                    alertCount > 0
                      ? `${alertCount} threshold violation(s) flagged during inspection.`
                      : `Evaluated ${event.rules_evaluated} safety rule(s) with zero violations.`;

                  if (hasRunningGuard) {
                    let updatedOne = false;
                    return prev.map((s) => {
                      if (!updatedOne && s.type === "guard" && s.status === "running") {
                        updatedOne = true;
                        return {
                          ...s,
                          status: guardStatus,
                          subtitle: guardSubtitle,
                          detail: guardDetail,
                          alerts: event.alerts,
                          hasCriticalViolation: event.has_critical_violation,
                          durationMs: s.startedAtMs !== undefined ? nowMs - s.startedAtMs : undefined,
                        };
                      }
                      return s;
                    });
                  }
                  return [
                    ...prev,
                    {
                      id: `step-${Date.now()}-${stepCounter}`,
                      index: stepCounter++,
                      type: "guard",
                      status: guardStatus,
                      title: "Safety & Data Guard",
                      subtitle: guardSubtitle,
                      detail: guardDetail,
                      alerts: event.alerts,
                      hasCriticalViolation: event.has_critical_violation,
                      timestamp: now,
                      startedAtMs: nowMs,
                    },
                  ];
                });
              } else if (event.event === "ai_message") {
                setFinalResponse(event.content);
                setExecutionSteps((prev) => {
                  const runningIdx = prev.findIndex((s) => s.type === "agent" && s.status === "running");
                  let targetIdx = runningIdx;
                  if (targetIdx < 0) {
                    for (let i = prev.length - 1; i >= 0; i -= 1) {
                      if (prev[i].type === "agent") {
                        targetIdx = i;
                        break;
                      }
                    }
                  }
                  if (targetIdx >= 0) {
                    return prev.map((s, i) =>
                      i === targetIdx
                        ? {
                            ...s,
                            status: "completed" as const,
                            subtitle: "Response ready",
                            detail: event.content,
                            durationMs: s.startedAtMs !== undefined ? nowMs - s.startedAtMs : undefined,
                          }
                        : s
                    );
                  }
                  return [
                    ...prev,
                    {
                      id: `step-${Date.now()}-${stepCounter}`,
                      index: stepCounter++,
                      type: "ai_thought" as const,
                      status: "completed" as const,
                      title: "Model response",
                      subtitle: "Response ready",
                      detail: event.content,
                      timestamp: now,
                      startedAtMs: nowMs,
                    },
                  ];
                });
              } else if (event.event === "completed") {
                setMissionPlan((prev) => prev.map((p) => ({ ...p, status: "completed" as const })));
                setExecutionSteps((prev) =>
                  prev
                    .filter((s) => s.type !== "start")
                    .map((s) =>
                      s.status === "running"
                        ? {
                            ...s,
                            status: "completed" as const,
                            durationMs: s.startedAtMs !== undefined ? nowMs - s.startedAtMs : undefined,
                          }
                        : s
                    )
                );
              } else if (event.event === "error") {
                setExecutionSteps((prev) => [
                  ...prev.map((s) =>
                    s.status === "running" ? { ...s, status: "error" as const } : s
                  ),
                  {
                    id: `step-${Date.now()}-${stepCounter}`,
                    index: stepCounter++,
                    type: "error",
                    status: "error",
                    title: "Execution Error",
                    detail: event.message,
                    timestamp: now,
                    startedAtMs: nowMs,
                  },
                ]);
              }
            }); // end flushSync
          },
          onError: (err) => {
            console.error("Stream execution error:", err);
            setExecutionSteps((prev) => [
              ...prev.map((s) =>
                s.status === "running" ? { ...s, status: "error" as const } : s
              ),
              {
                id: `step-${Date.now()}-${stepCounter}`,
                index: stepCounter++,
                type: "error",
                status: "error",
                title: "Transport / Network Error",
                detail: err.message,
                timestamp: new Date().toLocaleTimeString(),
              },
            ]);
            setIsStreaming(false);
          },
          onFinish: () => {
            setExecutionSteps((prev) =>
              prev.map((s) =>
                s.status === "running"
                  ? {
                      ...s,
                      status: "completed" as const,
                      durationMs:
                        s.startedAtMs !== undefined ? performance.now() - s.startedAtMs : undefined,
                    }
                  : s
              )
            );
            setIsStreaming(false);
            refreshHealth();
            loadAuditData();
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
    let newEp: EndpointItem;
    if (payload.source_id) {
      newEp = await createSourceEndpoint(payload.source_id, payload);
    } else {
      newEp = await createWorkspaceEndpoint(selectedWorkspaceId, payload);
    }
    setEndpoints((prev) => [...prev, newEp]);
    await loadSourcesData(selectedWorkspaceId);
    await loadAuditData();
  };

  const handleOpenEditEndpoint = (endpoint: EndpointItem) => {
    setEditingEndpoint(endpoint);
    setIsEditModalOpen(true);
  };

  const handleUpdateEndpoint = async (
    endpointId: string,
    payload: UpdateEndpointPayload
  ) => {
    if (!selectedWorkspaceId) return;
    await updateEndpoint(endpointId, payload);
    await Promise.all([
      fetchWorkspaceEndpoints(selectedWorkspaceId).then(setEndpoints),
      loadSourcesData(selectedWorkspaceId),
      loadAuditData(),
    ]);
  };

  const handleToggleEndpoint = async (endpoint: EndpointItem, enabled: boolean) => {
    if (!selectedWorkspaceId) return;
    await updateEndpoint(endpoint.id, { is_enabled: enabled });
    await Promise.all([
      fetchWorkspaceEndpoints(selectedWorkspaceId).then(setEndpoints),
      loadSourcesData(selectedWorkspaceId),
      loadAuditData(),
    ]);
  };

  const handleDeleteEndpoint = async (endpoint: EndpointItem) => {
    if (!selectedWorkspaceId) return;
    await deleteEndpoint(endpoint.id);
    await Promise.all([
      fetchWorkspaceEndpoints(selectedWorkspaceId).then(setEndpoints),
      loadSourcesData(selectedWorkspaceId),
      loadAuditData(),
    ]);
  };

  const handleDeleteSource = async (source: APISourceItem) => {
    if (!selectedWorkspaceId) return;
    await deleteAPISource(source.id);
    await Promise.all([
      loadSourcesData(selectedWorkspaceId),
      fetchWorkspaceEndpoints(selectedWorkspaceId).then(setEndpoints),
      loadAuditData(),
    ]);
  };

  const handleUpdateWorkspacePrompt = async (prompt: string) => {
    if (!selectedWorkspaceId) return;
    const updated = await updateWorkspace(selectedWorkspaceId, {
      system_prompt: prompt.trim() || null,
    });
    setWorkspaces((prev) =>
      prev.map((w) => (w.id === updated.id ? { ...w, system_prompt: updated.system_prompt } : w))
    );
    await loadAuditData();
  };

  const handleOpenAddEndpoint = (source?: APISourceItem) => {
    setTargetAddEndpointSource(source || null);
    setIsAddModalOpen(true);
  };

  const handleLogout = useCallback(() => {
    clearAuthSession();
    setAuthUser(null);
    setExecutionSteps([]);
    setMissionPlan([]);
    setFinalResponse("");
    setAlerts([]);
    setHasCriticalViolation(false);
  }, []);

  const handleCreateWorkspaceSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newWorkspaceName.trim() || isCreatingWorkspace) return;
    setIsCreatingWorkspace(true);
    try {
      const created = await createWorkspace({
        name: newWorkspaceName.trim(),
        description: newWorkspaceDesc.trim() || undefined,
      });
      setWorkspaces((prev) => [...prev, created]);
      setSelectedWorkspaceId(created.id);
      setNewWorkspaceName("");
      setNewWorkspaceDesc("");
      setIsCreateWorkspaceModalOpen(false);
    } catch (err) {
      alert(err instanceof Error ? err.message : "Failed to create workspace.");
    } finally {
      setIsCreatingWorkspace(false);
    }
  };

  const activeWorkspace = workspaces.find((w) => w.id === selectedWorkspaceId);

  if (isCheckingAuth) {
    return (
      <div className="min-h-screen bg-surface-base text-gray-100 flex items-center justify-center font-mono">
        <div className="tactile-convex p-8 rounded-2xl flex items-center space-x-4 border border-surface-border">
          <div className="w-5 h-5 rounded-full border-2 border-brand-500 border-t-transparent animate-spin" />
          <span className="text-sm text-gray-400">Verifying session...</span>
        </div>
      </div>
    );
  }

  if (!authUser) {
    return <LoginScreen onAuthenticated={(user) => setAuthUser(user)} />;
  }

  return (
    <div className="min-h-screen bg-surface-base text-gray-100 flex flex-col font-sans selection:bg-brand-600 selection:text-white">
      {/* Platform Header */}
      <Header
        health={health}
        workspaces={workspaces}
        selectedWorkspaceId={selectedWorkspaceId}
        onSelectWorkspace={setSelectedWorkspaceId}
        onOpenCreateWorkspace={() => setIsCreateWorkspaceModalOpen(true)}
        onOpenUsersAdmin={() => setIsUsersAdminModalOpen(true)}
        onRefreshHealth={refreshHealth}
        isRefreshingHealth={isRefreshingHealth}
        currentUser={authUser}
        onLogout={handleLogout}
      />

      <Suspense fallback={null}>
        {isUsersAdminModalOpen && authUser.is_platform_admin && (
          <UsersAdminModal
            isOpen={isUsersAdminModalOpen}
            onClose={() => setIsUsersAdminModalOpen(false)}
            currentUserId={authUser.id}
          />
        )}
      </Suspense>

      {isCreateWorkspaceModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-md tactile-convex rounded-2xl border border-surface-border p-6 space-y-4 font-mono">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-white uppercase tracking-wider">
                Create Isolated Workspace
              </h2>
              <button
                type="button"
                onClick={() => setIsCreateWorkspaceModalOpen(false)}
                className="text-gray-400 hover:text-white cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreateWorkspaceSubmit} className="space-y-4">
              <div>
                <label className="block text-[11px] text-gray-400 uppercase mb-1">
                  Workspace Name
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={newWorkspaceName}
                  onChange={(e) => setNewWorkspaceName(e.target.value)}
                  placeholder="e.g. IoT Fleet Telemetry"
                  className="w-full tactile-concave rounded-lg border border-surface-border px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>
              <div>
                <label className="block text-[11px] text-gray-400 uppercase mb-1">
                  Description (Optional)
                </label>
                <textarea
                  rows={2}
                  value={newWorkspaceDesc}
                  onChange={(e) => setNewWorkspaceDesc(e.target.value)}
                  placeholder="Purpose and scope of this workspace..."
                  className="w-full tactile-concave rounded-lg border border-surface-border px-3 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>
              <div className="flex justify-end space-x-2 pt-2">
                <button
                  type="button"
                  onClick={() => setIsCreateWorkspaceModalOpen(false)}
                  className="px-3 py-2 rounded-lg border border-surface-border text-xs text-gray-400 hover:text-white cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isCreatingWorkspace}
                  className="px-4 py-2 rounded-lg bg-brand-600 hover:bg-brand-500 text-white text-xs font-bold cursor-pointer disabled:opacity-50"
                >
                  {isCreatingWorkspace ? "Creating..." : "Create Workspace"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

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
            {/* Live Background Monitor Alerts Banner (visible across all tabs) */}
            {monitorStatus && monitorStatus.recent_alerts.length > 0 && (
              <div className="p-4 rounded-xl border border-amber-500/50 bg-amber-950/35 flex flex-col space-y-2.5 font-mono">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center space-x-2 text-xs font-bold text-amber-300 uppercase tracking-wider">
                    <Clock className="w-4 h-4 text-amber-400 animate-pulse" />
                    <span>
                      Scheduled Monitor Alerts ({monitorStatus.recent_alerts.length})
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      await clearMonitorAlerts(selectedWorkspaceId || undefined).catch(() => {});
                      fetchMonitorStatus(selectedWorkspaceId || undefined).then(setMonitorStatus).catch(() => {});
                    }}
                    className="flex items-center space-x-1 px-2.5 py-1 rounded-md text-[10px] text-gray-300 hover:text-white bg-surface-base/70 border border-surface-border cursor-pointer"
                  >
                    <X className="w-3 h-3" />
                    <span>Clear Alerts</span>
                  </button>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  {monitorStatus.recent_alerts.slice(0, 6).map((a) => (
                    <div
                      key={a.id}
                      className="p-2.5 rounded-lg bg-surface-base/80 border border-surface-border text-xs flex flex-col space-y-1"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-brand-300 font-bold">
                          {a.endpoint_operation_key} ({a.source_path})
                        </span>
                        <span
                          className={`text-[10px] px-1.5 py-0.2 rounded font-bold ${
                            a.severity === "CRITICAL"
                              ? "text-red-400 bg-red-500/15 border border-red-500/30"
                              : "text-amber-400 bg-amber-500/15 border border-amber-500/30"
                          }`}
                        >
                          {a.severity}
                        </span>
                      </div>
                      <p className="text-white text-[11px]">{a.message}</p>
                      <div className="text-[10px] text-gray-500 flex items-center justify-between">
                        <span>Observed: {String(a.observed_value)} | Limit: {JSON.stringify(a.threshold)}</span>
                        <span>{new Date(a.triggered_at).toLocaleTimeString()}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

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

                  <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
                    <button
                      type="button"
                      onClick={() => setIsLLMModalOpen(true)}
                      className="px-3 py-1 rounded-md tactile-btn text-brand-300 hover:text-white border border-brand-500/30 flex items-center space-x-1.5 cursor-pointer"
                      title="Switch LLM Provider & Model"
                    >
                      <Cpu className="w-3.5 h-3.5 text-brand-400" />
                      <span>
                        {activeWorkspace?.llm_config?.provider || "lm_studio"} ·{" "}
                        {activeWorkspace?.llm_config?.model_name || "local-model"}
                      </span>
                    </button>
                    <span className="px-3 py-1 rounded-md tactile-concave-sm text-gray-400 border border-surface-border">
                      Slug: {activeWorkspace?.slug || "N/A"}
                    </span>
                    <span className="px-3 py-1 rounded-md tactile-concave-sm text-emerald-400 border border-surface-border flex items-center space-x-1.5">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse"></span>
                      <span>GRAPH READY</span>
                    </span>
                  </div>
                </div>

                <Suspense fallback={null}>
                  {isLLMModalOpen && (
                    <LLMSettingsModal
                      isOpen={isLLMModalOpen}
                      onClose={() => setIsLLMModalOpen(false)}
                      workspaceName={activeWorkspace?.name || "Workspace"}
                      currentConfig={activeWorkspace?.llm_config}
                      onSave={handleSaveLLMConfig}
                      onTest={(cfg) => {
                        if (!selectedWorkspaceId) {
                          return Promise.reject(new Error("No workspace selected."));
                        }
                        return testWorkspaceLLM(selectedWorkspaceId, cfg);
                      }}
                    />
                  )}
                </Suspense>

                {/* 2. Agent Persona & System Directives */}
                <AgentPersonaCard
                  workspace={activeWorkspace}
                  onSavePrompt={handleUpdateWorkspacePrompt}
                />

                {/* 3. Safety Alert Banner */}
                <SafetyAlertBanner
                  alerts={alerts}
                  hasCriticalViolation={hasCriticalViolation}
                  onDismiss={() => {
                    setAlerts([]);
                    setHasCriticalViolation(false);
                  }}
                />

                {/* 4. Prompt Directive Console */}
                <PromptConsole
                  prompt={prompt}
                  onChangePrompt={setPrompt}
                  onSubmit={handleExecuteQuery}
                  onAbort={handleAbortStream}
                  isStreaming={isStreaming}
                  disabled={!selectedWorkspaceId}
                  sessionId={sessionId}
                  onResetSession={handleResetSession}
                  enableChart={enableChart}
                  onToggleChart={() => setEnableChart((v) => !v)}
                  enableRuleProposal={enableRuleProposal}
                  onToggleRuleProposal={() => setEnableRuleProposal((v) => !v)}
                />

                {/* 4. Live Row-by-Row LangGraph Execution Trace */}
                <LiveExecutionStepper
                  steps={executionSteps}
                  plan={missionPlan}
                  isStreaming={isStreaming}
                />

                {/* 5. Final Answer / Response Card */}
                <FinalResponseCard
                  response={finalResponse}
                  isStreaming={isStreaming}
                  hasAlerts={alerts.length > 0}
                  endpoints={endpoints}
                  onApproveRuleProposal={async (epId, payload: CreateEndpointRulePayload) => {
                    await createEndpointRule(epId, payload);
                    await Promise.all([
                      fetchSafetyRules(selectedWorkspaceId || undefined)
                        .then(setSafetyRules)
                        .catch(() => {}),
                      fetchMonitorStatus(selectedWorkspaceId || undefined)
                        .then(setMonitorStatus)
                        .catch(() => {}),
                      loadAuditData(),
                    ]);
                  }}
                />
              </div>
            )}

            {/* API Registry Deck */}
            {activeTab === "registry" && (
              <div className="flex-1 flex flex-col space-y-6">
                {/* Header Deck */}
                <div className="tactile-convex p-5 rounded-xl border border-surface-border flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div className="flex items-center space-x-3">
                    <div className="w-9 h-9 rounded-lg tactile-concave flex items-center justify-center text-brand-400 border border-brand-500/20">
                      <Layers className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-sm font-bold text-white font-mono tracking-wide uppercase">
                        DYNAMIC API & TOOL REGISTRY
                      </h2>
                      <p className="text-xs text-gray-400 font-mono">
                        Workspace: <span className="text-brand-300 font-semibold">{activeWorkspace?.name}</span> • {apiSources.length} Connected Sources • {endpoints.length} Mounted Endpoints
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center space-x-2.5">
                    <button
                      type="button"
                      onClick={() => setIsImportModalOpen(true)}
                      className="tactile-btn flex items-center space-x-2 px-3.5 py-2 rounded-lg text-xs font-mono font-bold text-emerald-300 border border-emerald-500/40 hover:text-white cursor-pointer transition-all bg-emerald-500/10"
                    >
                      <Upload className="w-4 h-4 text-emerald-400" />
                      <span>IMPORT FILE (JSON / YAML)</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => setIsRegisterSourceModalOpen(true)}
                      className="tactile-btn flex items-center space-x-2 px-4 py-2 rounded-lg text-xs font-mono font-bold text-brand-300 border border-brand-500/40 hover:text-white cursor-pointer transition-all bg-brand-500/10"
                    >
                      <Key className="w-4 h-4 text-brand-400" />
                      <span>REGISTER API SOURCE (AUTH)</span>
                    </button>
                  </div>
                </div>

                {/* Section 1: Connected Upstream API Sources */}
                <div className="flex flex-col space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center space-x-2">
                      <Server className="w-4 h-4 text-brand-400" />
                      <h3 className="text-xs font-bold text-white font-mono tracking-wider uppercase">
                        Configured Upstream API Sources
                      </h3>
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-surface-subtle text-brand-300 border border-surface-border">
                        {apiSources.length} Sources
                      </span>
                    </div>
                    <span className="text-[10px] font-mono text-gray-500">
                      Credentials validated & isolated per workspace
                    </span>
                  </div>

                  {apiSources.length === 0 ? (
                    <div className="tactile-concave rounded-xl border border-surface-border p-6 flex flex-col items-center justify-center text-center text-gray-500 font-mono space-y-2">
                      <p className="text-xs">No explicit upstream API sources configured yet.</p>
                      <button
                        type="button"
                        onClick={() => setIsRegisterSourceModalOpen(true)}
                        className="tactile-btn px-4 py-1.5 rounded-lg text-xs text-brand-300 border border-brand-500/30 font-mono font-bold cursor-pointer"
                      >
                        + Register First API Source (With Auth)
                      </button>
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 gap-4">
                      {apiSources.map((source) => (
                        <APISourceCard
                          key={source.id}
                          source={source}
                          endpoints={endpoints}
                          onAddEndpointClick={handleOpenAddEndpoint}
                          onDeleteClick={handleDeleteSource}
                          onEditEndpoint={handleOpenEditEndpoint}
                          onManageEndpointRules={(ep) => setRulesEndpoint(ep)}
                          onDeleteEndpoint={handleDeleteEndpoint}
                          onToggleEndpoint={handleToggleEndpoint}
                        />
                      ))}
                    </div>
                  )}
                </div>

                {/* Lazy-Loaded Modals */}
                <Suspense fallback={null}>
                  {isAddModalOpen && (
                    <AddEndpointModal
                      isOpen={isAddModalOpen}
                      onClose={() => {
                        setIsAddModalOpen(false);
                        setTargetAddEndpointSource(null);
                      }}
                      onSubmit={handleCreateEndpoint}
                      workspaceName={activeWorkspace?.name || "Workspace"}
                      targetSource={targetAddEndpointSource}
                      sources={apiSources}
                    />
                  )}

                  {isEditModalOpen && (
                    <EditEndpointModal
                      isOpen={isEditModalOpen}
                      onClose={() => {
                        setIsEditModalOpen(false);
                        setEditingEndpoint(null);
                      }}
                      endpoint={editingEndpoint}
                      onSubmit={handleUpdateEndpoint}
                      workspaceName={activeWorkspace?.name || "Workspace"}
                    />
                  )}

                  {isRegisterSourceModalOpen && (
                    <RegisterSourceModal
                      isOpen={isRegisterSourceModalOpen}
                      onClose={() => setIsRegisterSourceModalOpen(false)}
                      onSubmit={handleCreateSource}
                      workspaceName={activeWorkspace?.name || "Workspace"}
                    />
                  )}

                  {isImportModalOpen && (
                    <ImportOpenAPIModal
                      isOpen={isImportModalOpen}
                      onClose={() => setIsImportModalOpen(false)}
                      workspaceName={activeWorkspace?.name || "Workspace"}
                      onPreview={(file: File) => {
                        if (!selectedWorkspaceId) {
                          return Promise.reject(new Error("No workspace selected."));
                        }
                        return previewOpenAPISourceImport(selectedWorkspaceId, file);
                      }}
                      onImport={async (file: File, options: ImportOpenAPISourceOptions) => {
                        if (!selectedWorkspaceId) return;
                        await importOpenAPISource(selectedWorkspaceId, file, options);
                        await Promise.all([
                          loadSourcesData(selectedWorkspaceId),
                          fetchWorkspaceEndpoints(selectedWorkspaceId).then(setEndpoints),
                          loadAuditData(),
                        ]);
                      }}
                      onPreviewUrl={(url: string) => {
                        if (!selectedWorkspaceId) {
                          return Promise.reject(new Error("No workspace selected."));
                        }
                        return previewOpenAPIURLImport(selectedWorkspaceId, url);
                      }}
                      onImportUrl={async (url: string, options: ImportOpenAPISourceOptions) => {
                        if (!selectedWorkspaceId) return;
                        await importOpenAPIURLSource(selectedWorkspaceId, url, options);
                        await Promise.all([
                          loadSourcesData(selectedWorkspaceId),
                          fetchWorkspaceEndpoints(selectedWorkspaceId).then(setEndpoints),
                          loadAuditData(),
                        ]);
                      }}
                    />
                  )}

                  {rulesEndpoint !== null && (
                    <EndpointRulesModal
                      isOpen={rulesEndpoint !== null}
                      onClose={() => setRulesEndpoint(null)}
                      endpoint={rulesEndpoint}
                      onRulesChanged={() => {
                        fetchSafetyRules(selectedWorkspaceId || undefined).then(setSafetyRules).catch(() => {});
                        loadAuditData();
                      }}
                    />
                  )}
                </Suspense>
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
                  {safetyRules.length === 0 ? (
                    <div className="tactile-concave rounded-xl border border-surface-border p-6 text-center text-xs font-mono text-gray-500">
                      No active rules configured. Open any endpoint in API Registry and click the shield icon to create dynamic rules.
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      {safetyRules.map((rule) => {
                        const runtimeState = monitorStatus?.rule_states?.[`${rule.metric}::${rule.rule_id}`];
                        return (
                        <div
                          key={`${rule.metric}-${rule.rule_id}`}
                          className="tactile-convex p-4 rounded-xl border border-surface-border flex flex-col justify-between"
                        >
                          <div>
                            <div className="flex items-center justify-between gap-2 mb-2">
                              <div className="flex items-center flex-wrap gap-1.5 min-w-0">
                                <span className="text-xs font-mono font-bold text-brand-300 truncate">
                                  {rule.endpoint_operation_key || rule.metric}
                                </span>
                                {rule.source_path && (
                                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-surface-subtle text-emerald-300 border border-surface-border">
                                    {rule.source_path}
                                  </span>
                                )}
                                {rule.when_path && (
                                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-purple-500/15 text-purple-300 border border-purple-500/30">
                                    when {rule.when_path} == {String(rule.when_equals)}
                                  </span>
                                )}
                                {rule.monitor_interval_seconds && (
                                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 flex items-center space-x-1">
                                    <Clock className="w-2.5 h-2.5" />
                                    <span>
                                      {rule.monitor_enabled
                                        ? `Every ${rule.monitor_interval_seconds}s`
                                        : `Paused (${rule.monitor_interval_seconds}s)`}
                                    </span>
                                  </span>
                                )}
                              </div>
                              <div className="flex items-center space-x-1 shrink-0">
                                <span
                                  className={`text-[10px] font-mono px-2 py-0.5 rounded font-bold ${
                                    rule.severity === "CRITICAL"
                                      ? "bg-red-500/10 text-red-400 border border-red-500/30 glow-red"
                                      : rule.severity === "WARNING"
                                      ? "bg-amber-500/10 text-amber-400 border border-amber-500/30"
                                      : "bg-blue-500/10 text-blue-300 border border-blue-500/30"
                                  }`}
                                >
                                  {rule.severity}
                                </span>
                                {rule.monitor_interval_seconds && (
                                  <>
                                    <button
                                      type="button"
                                      onClick={async () => {
                                        await updateMonitorRule(rule.metric, rule.rule_id, {
                                          monitor_enabled: !rule.monitor_enabled,
                                        });
                                        const updated = await fetchSafetyRules().catch(() => []);
                                        setSafetyRules(updated);
                                      }}
                                      title={rule.monitor_enabled ? "Pause Timer" : "Resume Timer"}
                                      className="p-1 rounded hover:bg-surface-subtle text-gray-400 hover:text-cyan-300 transition-colors cursor-pointer"
                                    >
                                      {rule.monitor_enabled ? (
                                        <Pause className="w-3.5 h-3.5" />
                                      ) : (
                                        <Play className="w-3.5 h-3.5" />
                                      )}
                                    </button>
                                    <button
                                      type="button"
                                      onClick={async () => {
                                        await checkMonitorRuleNow(rule.metric, rule.rule_id).catch(() => {});
                                        fetchMonitorStatus(selectedWorkspaceId || undefined).then(setMonitorStatus).catch(() => {});
                                        loadAuditData();
                                      }}
                                      title="Run Monitor Check Now"
                                      className="p-1 rounded hover:bg-emerald-500/15 text-gray-400 hover:text-emerald-300 transition-colors cursor-pointer"
                                    >
                                      <Clock className="w-3.5 h-3.5" />
                                    </button>
                                  </>
                                )}
                                <button
                                  type="button"
                                  onClick={async () => {
                                    await deleteSafetyRule(rule.metric, rule.rule_id);
                                    const updated = await fetchSafetyRules().catch(() => []);
                                    setSafetyRules(updated);
                                    loadAuditData();
                                  }}
                                  title="Delete Rule"
                                  className="p-1 rounded hover:bg-red-500/15 text-gray-500 hover:text-red-400 transition-colors cursor-pointer"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </div>
                            <p className="text-xs font-mono text-gray-300 mb-2">{rule.message}</p>
                            {runtimeState && (
                              <p className="text-[10px] font-mono text-gray-500 mb-2">
                                Last check: {new Date(runtimeState.last_checked_at).toLocaleTimeString()} · Value:{" "}
                                <span className="text-gray-300">{String(runtimeState.last_value ?? "—")}</span> · Status:{" "}
                                <span
                                  className={
                                    runtimeState.last_status === "triggered"
                                      ? "text-amber-400 font-bold"
                                      : runtimeState.last_status === "error"
                                      ? "text-red-400"
                                      : "text-emerald-400"
                                  }
                                >
                                  {runtimeState.last_status}
                                </span>
                              </p>
                            )}
                          </div>
                          <div className="p-2 rounded bg-surface-base border border-surface-border text-[11px] font-mono text-gray-400 flex items-center justify-between gap-2">
                            <span className="truncate">ID: {rule.rule_id}</span>
                            <span className="shrink-0 text-white">
                              {rule.operator} {JSON.stringify(rule.threshold)}
                              {rule.unit ? ` ${rule.unit}` : ""}
                            </span>
                          </div>
                        </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* Historical Time-Series Measurements Chart */}
                {selectedWorkspaceId && <MetricHistoryPanel workspaceId={selectedWorkspaceId} />}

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
