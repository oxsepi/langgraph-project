import React, { useState, useEffect } from "react";
import {
  Brain,
  Wrench,
  CheckCircle2,
  AlertOctagon,
  ShieldAlert,
  Loader2,
  Clock,
  Terminal,
  ListTodo,
  ArrowRight,
  Copy,
  Check,
  Activity,
  Layers,
} from "lucide-react";
import { SafetyAlert } from "../../types/rules";
import { PlanItem } from "../../types/agent";

export interface ExecutionGraphNode {
  id: string;
  index: number;
  type:
    | "start"
    | "context"
    | "agent"
    | "plan"
    | "tool_call"
    | "tool_result"
    | "guard"
    | "ai_thought"
    | "completed"
    | "error";
  status?: "running" | "completed" | "error";
  title: string;
  subtitle?: string;
  detail?: string;
  toolName?: string;
  args?: Record<string, unknown>;
  output?: Record<string, unknown> | string | null;
  alerts?: SafetyAlert[];
  hasCriticalViolation?: boolean;
  timestamp: string;
  startedAtMs?: number;
  durationMs?: number;
  round?: number;
  plan?: PlanItem[];
}

interface InteractiveExecutionGraphProps {
  steps: ExecutionGraphNode[];
  plan?: PlanItem[];
  isStreaming: boolean;
}

export const InteractiveExecutionGraph: React.FC<InteractiveExecutionGraphProps> = ({
  steps,
  plan,
  isStreaming,
}) => {
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"output" | "args" | "alerts" | "raw">("output");

  // Automatically select the latest step as it streams in
  useEffect(() => {
    if (steps.length > 0) {
      setSelectedNodeId(steps[steps.length - 1].id);
    }
  }, [steps.length]);

  const selectedNode = steps.find((s) => s.id === selectedNodeId) || steps[steps.length - 1];

  const handleCopy = async (text: string, key: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(null), 2000);
    } catch {
      // Clipboard fallback
    }
  };

  if (steps.length === 0) {
    return (
      <div className="tactile-concave rounded-xl border border-surface-border p-8 flex flex-col items-center justify-center text-center text-gray-500 font-mono">
        <Clock className="w-8 h-8 mb-2 text-gray-600" />
        <p className="text-xs font-bold text-gray-400">No active mission execution graph.</p>
        <p className="text-[11px] text-gray-600 mt-1">
          Enter an operational directive above to watch the reactive graph plan, dispatch tools, and synthesize data in real-time.
        </p>
      </div>
    );
  }

  const getNodeIcon = (type: ExecutionGraphNode["type"], isLatest: boolean) => {
    if (isLatest && isStreaming) {
      return <Loader2 className="w-4 h-4 text-brand-400 animate-spin" />;
    }
    switch (type) {
      case "start":
        return <Terminal className="w-4 h-4 text-blue-400" />;
      case "plan":
        return <ListTodo className="w-4 h-4 text-purple-400" />;
      case "tool_call":
        return <Wrench className="w-4 h-4 text-amber-400" />;
      case "tool_result":
        return <Activity className="w-4 h-4 text-emerald-400" />;
      case "guard":
        return <ShieldAlert className="w-4 h-4 text-red-400" />;
      case "ai_thought":
        return <Brain className="w-4 h-4 text-brand-400" />;
      case "completed":
        return <CheckCircle2 className="w-4 h-4 text-emerald-400" />;
      case "error":
        return <AlertOctagon className="w-4 h-4 text-red-500" />;
      default:
        return <Activity className="w-4 h-4 text-gray-400" />;
    }
  };

  return (
    <div className="tactile-convex p-5 rounded-xl border border-surface-border flex flex-col space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-surface-border/60 pb-3">
        <div className="flex items-center space-x-2.5">
          <Layers className="w-4 h-4 text-brand-400" />
          <h3 className="text-xs font-bold text-white font-mono uppercase tracking-wider">
            Plan-and-Solve Execution Graph
          </h3>
          <span className="text-xs font-mono px-2 py-0.5 rounded bg-surface-card border border-surface-border text-gray-300">
            {steps.length} Nodes Dispatched
          </span>
          {plan && plan.length > 0 && (
            <span className="text-xs font-mono px-2 py-0.5 rounded bg-purple-950/50 border border-purple-800/60 text-purple-300">
              {plan.length} Sub-Tasks Planned
            </span>
          )}
        </div>

        {isStreaming && (
          <div className="flex items-center space-x-2 text-xs font-mono text-brand-400">
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
            <span>Graph Actively Reasoning...</span>
          </div>
        )}
      </div>

      {/* Sub-Tasks Checklist Banner (if plan exists) */}
      {plan && plan.length > 0 && (
        <div className="tactile-concave rounded-lg p-3 border border-purple-900/40 bg-purple-950/10 flex flex-col space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-mono font-bold text-purple-300 uppercase tracking-wide flex items-center space-x-1.5">
              <ListTodo className="w-3.5 h-3.5 text-purple-400" />
              <span>Decomposed Mission Checklist:</span>
            </span>
            <span className="text-[10px] font-mono text-purple-400/80">
              {plan.filter((p) => p.status === "completed").length} of {plan.length} completed
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
            {plan.map((task) => (
              <div
                key={task.id}
                className={`p-2 rounded border text-xs font-mono flex items-center justify-between transition-all ${
                  task.status === "completed"
                    ? "bg-emerald-950/20 border-emerald-800/40 text-emerald-300"
                    : task.status === "executing"
                    ? "bg-amber-950/20 border-amber-800/40 text-amber-300 animate-pulse"
                    : "bg-surface-card border-surface-border text-gray-400"
                }`}
              >
                <div className="flex items-center space-x-2 truncate">
                  <span className="font-bold text-[10px] px-1.5 py-0.5 rounded bg-surface-bg border border-surface-border">
                    #{task.id}
                  </span>
                  <span className="font-semibold truncate">{task.tool}</span>
                </div>
                <span
                  className={`text-[9px] font-mono uppercase px-1.5 py-0.5 rounded font-bold ${
                    task.status === "completed"
                      ? "bg-emerald-900/60 text-emerald-300"
                      : task.status === "executing"
                      ? "bg-amber-900/60 text-amber-300"
                      : "bg-gray-800 text-gray-400"
                  }`}
                >
                  {task.status}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Horizontal Graph Node Timeline */}
      <div className="overflow-x-auto pb-2 pt-1 scrollbar-thin">
        <div className="flex items-center space-x-2 min-w-max px-1">
          {steps.map((node, idx) => {
            const isSelected = selectedNode?.id === node.id;
            const isLatest = idx === steps.length - 1;
            const isError = node.type === "error" || node.hasCriticalViolation;

            return (
              <React.Fragment key={node.id}>
                {/* Node Box */}
                <button
                  type="button"
                  onClick={() => setSelectedNodeId(node.id)}
                  className={`relative flex flex-col p-3 rounded-xl border text-left font-mono transition-all cursor-pointer group min-w-[150px] max-w-[200px] ${
                    isSelected
                      ? "tactile-convex-selected border-brand-500 shadow-lg shadow-brand-500/10 ring-1 ring-brand-500/50"
                      : isError
                      ? "bg-red-950/20 border-red-500/40 hover:border-red-400"
                      : isLatest && isStreaming
                      ? "bg-brand-950/20 border-brand-500/40 animate-pulse"
                      : "tactile-convex-sm border-surface-border hover:border-gray-500"
                  }`}
                >
                  {/* Top Bar: Icon + Step Index + Timestamp */}
                  <div className="flex items-center justify-between w-full mb-1.5">
                    <div className="flex items-center space-x-1.5">
                      <div className="p-1 rounded bg-surface-bg/80 border border-surface-border">
                        {getNodeIcon(node.type, isLatest)}
                      </div>
                      <span className="text-[10px] text-gray-400 font-bold">
                        #{node.index}
                      </span>
                    </div>
                    <span className="text-[9px] text-gray-500 font-mono">
                      {node.timestamp}
                    </span>
                  </div>

                  {/* Title & Subtitle */}
                  <div className="truncate w-full">
                    <p className={`text-xs font-bold truncate ${isSelected ? "text-brand-300" : "text-white"}`}>
                      {node.title}
                    </p>
                    {node.toolName && (
                      <p className="text-[10px] text-brand-400 font-mono truncate mt-0.5">
                        {node.toolName}
                      </p>
                    )}
                  </div>

                  {/* Status Indicator Pill */}
                  <div className="flex items-center justify-between mt-2 pt-1.5 border-t border-surface-border/40 w-full text-[9px]">
                    <span className="text-gray-400 uppercase font-mono tracking-tight">
                      {node.type.replace("_", " ")}
                    </span>
                    {node.alerts && node.alerts.length > 0 && (
                      <span className="px-1 py-0.2 rounded bg-amber-950 text-amber-300 border border-amber-800 font-bold">
                        {node.alerts.length} Alert
                      </span>
                    )}
                  </div>

                  {/* Active selection arrow pointing down to Inspector */}
                  {isSelected && (
                    <div className="absolute -bottom-2 left-1/2 -translate-x-1/2 w-0 h-0 border-x-4 border-x-transparent border-t-4 border-t-brand-500" />
                  )}
                </button>

                {/* Connecting Edge Arrow */}
                {idx < steps.length - 1 && (
                  <div className="flex items-center text-gray-600 px-0.5">
                    <ArrowRight className="w-3.5 h-3.5 text-gray-500" />
                  </div>
                )}
              </React.Fragment>
            );
          })}
        </div>
      </div>

      {/* Node Inspector Drawer (کادر بازرسی داده‌های رد و بدل شده در زیر گراف) */}
      {selectedNode && (
        <div className="tactile-concave rounded-xl border border-surface-border p-4 flex flex-col space-y-3 transition-all">
          {/* Inspector Header */}
          <div className="flex items-center justify-between border-b border-surface-border/60 pb-2.5">
            <div className="flex items-center space-x-2 font-mono">
              <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-brand-950/80 text-brand-300 border border-brand-800">
                Step #{selectedNode.index} Inspector
              </span>
              <h4 className="text-xs font-bold text-white">
                {selectedNode.title}
              </h4>
              {selectedNode.toolName && (
                <span className="text-xs text-gray-400">
                  ({selectedNode.toolName})
                </span>
              )}
            </div>

            {/* Inspector Tab Selector */}
            <div className="flex items-center space-x-1 text-xs font-mono">
              <button
                type="button"
                onClick={() => setActiveTab("output")}
                className={`px-2.5 py-1 rounded cursor-pointer transition-all ${
                  activeTab === "output"
                    ? "bg-brand-500/20 text-brand-300 border border-brand-500/40 font-bold"
                    : "text-gray-400 hover:text-white"
                }`}
              >
                Telemetry Output
              </button>
              {selectedNode.args && (
                <button
                  type="button"
                  onClick={() => setActiveTab("args")}
                  className={`px-2.5 py-1 rounded cursor-pointer transition-all ${
                    activeTab === "args"
                      ? "bg-brand-500/20 text-brand-300 border border-brand-500/40 font-bold"
                      : "text-gray-400 hover:text-white"
                  }`}
                >
                  Parameters
                </button>
              )}
              {selectedNode.alerts && selectedNode.alerts.length > 0 && (
                <button
                  type="button"
                  onClick={() => setActiveTab("alerts")}
                  className={`px-2.5 py-1 rounded cursor-pointer transition-all ${
                    activeTab === "alerts"
                      ? "bg-amber-500/20 text-amber-300 border border-amber-500/40 font-bold"
                      : "text-amber-400 hover:text-amber-200"
                  }`}
                >
                  Alerts ({selectedNode.alerts.length})
                </button>
              )}
              <button
                type="button"
                onClick={() => setActiveTab("raw")}
                className={`px-2.5 py-1 rounded cursor-pointer transition-all ${
                  activeTab === "raw"
                    ? "bg-brand-500/20 text-brand-300 border border-brand-500/40 font-bold"
                    : "text-gray-400 hover:text-white"
                }`}
              >
                Raw Details
              </button>
            </div>
          </div>

          {/* Tab 1: Telemetry Output */}
          {activeTab === "output" && (
            <div className="relative">
              <div className="flex items-center justify-between text-[11px] font-mono text-gray-400 mb-1">
                <span>Received Telemetry & Result:</span>
                {selectedNode.output && (
                  <button
                    type="button"
                    onClick={() =>
                      handleCopy(
                        typeof selectedNode.output === "string"
                          ? selectedNode.output
                          : JSON.stringify(selectedNode.output, null, 2),
                        "output"
                      )
                    }
                    className="flex items-center space-x-1 text-gray-400 hover:text-white cursor-pointer"
                  >
                    {copiedKey === "output" ? (
                      <>
                        <Check className="w-3 h-3 text-emerald-400" />
                        <span className="text-emerald-400">Copied</span>
                      </>
                    ) : (
                      <>
                        <Copy className="w-3 h-3" />
                        <span>Copy Output</span>
                      </>
                    )}
                  </button>
                )}
              </div>
              <pre className="text-xs font-mono text-gray-200 bg-surface-bg p-3 rounded-lg border border-surface-border overflow-x-auto max-h-64 scrollbar-thin whitespace-pre-wrap">
                {selectedNode.output
                  ? typeof selectedNode.output === "string"
                    ? selectedNode.output
                    : JSON.stringify(selectedNode.output, null, 2)
                  : selectedNode.detail || "No direct output payload for this node."}
              </pre>
            </div>
          )}

          {/* Tab 2: Parameters */}
          {activeTab === "args" && selectedNode.args && (
            <div className="relative">
              <div className="flex items-center justify-between text-[11px] font-mono text-gray-400 mb-1">
                <span>Input Parameters & Dispatched Arguments:</span>
                <button
                  type="button"
                  onClick={() =>
                    handleCopy(JSON.stringify(selectedNode.args, null, 2), "args")
                  }
                  className="flex items-center space-x-1 text-gray-400 hover:text-white cursor-pointer"
                >
                  {copiedKey === "args" ? (
                    <>
                      <Check className="w-3 h-3 text-emerald-400" />
                      <span className="text-emerald-400">Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-3 h-3" />
                      <span>Copy Arguments</span>
                    </>
                  )}
                </button>
              </div>
              <pre className="text-xs font-mono text-amber-300 bg-surface-bg p-3 rounded-lg border border-surface-border overflow-x-auto max-h-64 scrollbar-thin">
                {JSON.stringify(selectedNode.args, null, 2)}
              </pre>
            </div>
          )}

          {/* Tab 3: Alerts */}
          {activeTab === "alerts" && selectedNode.alerts && (
            <div className="flex flex-col space-y-2">
              <span className="text-[11px] font-mono text-amber-400 font-bold">
                Triggered Guardrail Violations:
              </span>
              {selectedNode.alerts.map((alert, aIdx) => (
                <div
                  key={aIdx}
                  className="p-3 rounded-lg bg-amber-950/30 border border-amber-800/60 font-mono text-xs flex flex-col space-y-1"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-amber-300">
                      Rule: {alert.rule_id} ({alert.metric})
                    </span>
                    <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-amber-900 text-amber-200">
                      {alert.severity}
                    </span>
                  </div>
                  <p className="text-gray-300 text-[11px]">{alert.message}</p>
                  <div className="text-[10px] text-gray-400 flex items-center space-x-3 pt-1">
                    <span>Observed: {String(alert.observed_value)}</span>
                    <span>Threshold: {String(alert.threshold)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Tab 4: Raw Details */}
          {activeTab === "raw" && (
            <pre className="text-[11px] font-mono text-gray-400 bg-surface-bg p-3 rounded-lg border border-surface-border overflow-x-auto max-h-64 scrollbar-thin">
              {JSON.stringify(
                {
                  id: selectedNode.id,
                  type: selectedNode.type,
                  toolName: selectedNode.toolName,
                  timestamp: selectedNode.timestamp,
                  detail: selectedNode.detail,
                  hasCriticalViolation: selectedNode.hasCriticalViolation,
                },
                null,
                2
              )}
            </pre>
          )}
        </div>
      )}
    </div>
  );
};
