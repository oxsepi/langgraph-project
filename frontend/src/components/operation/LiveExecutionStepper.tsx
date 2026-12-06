import React, { useState, useEffect, useRef } from "react";
import {
  Brain,
  Wrench,
  Database,
  CheckCircle2,
  AlertOctagon,
  ChevronDown,
  ChevronRight,
  ShieldAlert,
  ShieldCheck,
  ListTodo,
  Loader2,
  Clock,
  Terminal,
  Activity,
} from "lucide-react";
import { SafetyAlert } from "../../types/rules";
import { PlanItem } from "../../types/agent";

export type ExecutionStepType =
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

export interface ExecutionTraceStep {
  id: string;
  index: number;
  type: ExecutionStepType;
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

export type ExecutionGraphNode = ExecutionTraceStep;

interface LiveExecutionStepperProps {
  steps: ExecutionTraceStep[];
  plan?: PlanItem[];
  isStreaming: boolean;
}

function formatDuration(ms?: number): string | null {
  if (ms === undefined || ms === null) return null;
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

function LiveStepTimer({ startedAtMs }: { startedAtMs?: number }) {
  const [elapsedSec, setElapsedSec] = useState<number>(0);

  useEffect(() => {
    const base = startedAtMs ?? performance.now();
    setElapsedSec(Math.max(0, Math.floor((performance.now() - base) / 1000)));
    const timer = setInterval(() => {
      setElapsedSec(Math.max(0, Math.floor((performance.now() - base) / 1000)));
    }, 1000);
    return () => clearInterval(timer);
  }, [startedAtMs]);

  return (
    <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/40 animate-pulse">
      LIVE{elapsedSec > 0 ? ` · ${elapsedSec}s` : ""}
    </span>
  );
}

export const LiveExecutionStepper: React.FC<LiveExecutionStepperProps> = ({
  steps,
  plan,
  isStreaming,
}) => {
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (isStreaming && scrollContainerRef.current) {
      scrollContainerRef.current.scrollTop = scrollContainerRef.current.scrollHeight;
    }
  }, [steps.length, isStreaming]);

  const toggleExpand = (id: string) => {
    setExpandedSteps((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  if (steps.length === 0) {
    return (
      <div className="tactile-concave rounded-xl border border-surface-border p-8 flex flex-col items-center justify-center text-center text-gray-500 font-mono">
        <Clock className="w-8 h-8 mb-2 text-gray-600" />
        <p className="text-xs">No active mission execution trace.</p>
        <p className="text-[11px] text-gray-600">
          Enter a prompt directive above to observe real-time LangGraph node state transitions.
        </p>
      </div>
    );
  }

  const completedTasks = plan ? plan.filter((p) => p.status === "completed").length : 0;

  return (
    <div className="tactile-convex p-5 rounded-xl border border-surface-border flex flex-col space-y-4">
      {/* Stepper Header */}
      <div className="flex items-center justify-between border-b border-surface-border/60 pb-3">
        <div className="flex items-center space-x-2.5">
          <Database className="w-4 h-4 text-brand-400" />
          <h3 className="text-xs font-bold text-white font-mono uppercase tracking-wider">
            ReAct Graph Execution Trace
          </h3>
          <span className="text-xs font-mono px-2 py-0.5 rounded bg-surface-card border border-surface-border text-gray-300">
            {steps.length} Nodes Logged
          </span>
          {plan && plan.length > 0 && (
            <span className="text-xs font-mono px-2 py-0.5 rounded bg-purple-500/10 border border-purple-500/30 text-purple-300">
              {completedTasks}/{plan.length} Tasks
            </span>
          )}
        </div>

        {isStreaming && (
          <div className="flex items-center space-x-2 text-xs font-mono text-brand-400">
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
            <span>Streaming Live Nodes...</span>
          </div>
        )}
      </div>

      {/* Steps Flow (Scrollable) */}
      <div
        ref={scrollContainerRef}
        className="flex flex-col space-y-3 max-h-[420px] overflow-y-auto pr-1.5"
      >
        {steps.map((step, idx) => {
          const isExpanded = !!expandedSteps[step.id];
          const isLatest = idx === steps.length - 1;
          const isRunning =
            step.status === "running" ||
            (isLatest && isStreaming && step.status !== "completed" && step.status !== "error");
          const isError = step.status === "error" || step.type === "error" || !!step.hasCriticalViolation;
          const durationText = formatDuration(step.durationMs);
          const hasExpandable = Boolean(
            step.args ||
              step.output !== undefined && step.output !== null ||
              step.detail ||
              (step.plan && step.plan.length > 0) ||
              (step.alerts && step.alerts.length > 0)
          );

          return (
            <div
              key={step.id}
              className={`rounded-lg border transition-all ${
                isError
                  ? "bg-red-950/20 border-red-500/40"
                  : isRunning
                  ? "bg-amber-950/15 border-amber-500/50"
                  : "tactile-convex-sm border-surface-border"
              }`}
            >
              {/* Step Header Summary */}
              <div
                onClick={() => hasExpandable && toggleExpand(step.id)}
                className={`p-3 flex items-center justify-between select-none ${
                  hasExpandable ? "cursor-pointer" : "cursor-default"
                }`}
              >
                <div className="flex items-center space-x-3 min-w-0">
                  {/* Step Index Badge */}
                  <span className="w-6 h-6 rounded-md tactile-concave text-[10px] font-mono font-bold flex items-center justify-center text-gray-300 border border-surface-border shrink-0">
                    {String(idx + 1).padStart(2, "0")}
                  </span>

                  {/* Step Node Icon */}
                  <div className="text-gray-400 shrink-0">
                    {isRunning ? (
                      <Loader2 className="w-4 h-4 text-amber-400 animate-spin" />
                    ) : step.type === "start" ? (
                      <Terminal className="w-4 h-4 text-blue-400" />
                    ) : step.type === "context" ? (
                      <Database className="w-4 h-4 text-cyan-400" />
                    ) : step.type === "agent" || step.type === "ai_thought" ? (
                      <Brain className="w-4 h-4 text-purple-400" />
                    ) : step.type === "plan" ? (
                      <ListTodo className="w-4 h-4 text-purple-300" />
                    ) : step.type === "tool_call" ? (
                      <Wrench className="w-4 h-4 text-brand-400" />
                    ) : step.type === "tool_result" ? (
                      <Activity className="w-4 h-4 text-emerald-400" />
                    ) : step.type === "guard" ? (
                      isError ? (
                        <ShieldAlert className="w-4 h-4 text-red-400" />
                      ) : (
                        <ShieldCheck className="w-4 h-4 text-teal-400" />
                      )
                    ) : step.type === "completed" ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                    ) : step.type === "error" ? (
                      <AlertOctagon className="w-4 h-4 text-red-400" />
                    ) : (
                      <Clock className="w-4 h-4 text-gray-400" />
                    )}
                  </div>

                  {/* Step Title & Node Tag */}
                  <div className="flex items-center flex-wrap gap-2 min-w-0">
                    <span className="text-xs font-mono font-semibold text-white">
                      {step.title}
                    </span>
                    {step.toolName && (
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-brand-500/10 text-brand-300 border border-brand-500/30">
                        {step.toolName}
                      </span>
                    )}
                    {step.subtitle && (
                      <span className="text-[11px] font-mono text-gray-400 truncate max-w-md">
                        {step.subtitle}
                      </span>
                    )}
                    {isRunning && <LiveStepTimer startedAtMs={step.startedAtMs} />}
                    {step.hasCriticalViolation && (
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-red-500/20 text-red-400 border border-red-500/40 flex items-center space-x-1">
                        <ShieldAlert className="w-3 h-3" />
                        <span>VIOLATION</span>
                      </span>
                    )}
                  </div>
                </div>

                {/* Right: Duration, Timestamp & Accordion Toggle */}
                <div className="flex items-center space-x-3 text-xs font-mono text-gray-500 shrink-0">
                  {durationText && !isRunning && (
                    <span className="text-[10px] text-gray-400 bg-surface-base px-1.5 py-0.5 rounded border border-surface-border">
                      {durationText}
                    </span>
                  )}
                  <span>{step.timestamp}</span>
                  {hasExpandable && (
                    <button type="button" className="text-gray-400 hover:text-white">
                      {isExpanded ? (
                        <ChevronDown className="w-4 h-4" />
                      ) : (
                        <ChevronRight className="w-4 h-4" />
                      )}
                    </button>
                  )}
                </div>
              </div>

              {/* Step Expanded Content (Details, Args, Raw Output, Plan, Alerts) */}
              {isExpanded && (
                <div className="px-3 pb-3 pt-2 border-t border-surface-border/50 text-xs font-mono flex flex-col space-y-2.5">
                  {step.detail && (
                    <div className="p-2.5 rounded bg-surface-base border border-surface-border text-gray-300 whitespace-pre-wrap break-words">
                      {step.detail}
                    </div>
                  )}

                  {step.plan && step.plan.length > 0 && (
                    <div>
                      <span className="text-[10px] text-purple-400 uppercase font-bold tracking-wider">
                        Decomposed Sub-Tasks ({step.plan.length}):
                      </span>
                      <div className="flex flex-col space-y-1 mt-1">
                        {step.plan.map((p) => (
                          <div
                            key={p.id}
                            className="p-2 rounded bg-surface-base border border-surface-border text-[11px] flex items-center justify-between gap-2 text-gray-300"
                          >
                            <span className="truncate">
                              #{p.id}{" "}
                              {p.description
                                ? `${p.description}${p.tool ? ` → ${p.tool}` : ""}`
                                : `${p.tool || "task"}(${JSON.stringify(p.args || {})})`}
                            </span>
                            <span
                              className={
                                p.status === "completed"
                                  ? "text-emerald-400 shrink-0"
                                  : p.status === "executing"
                                  ? "text-amber-400 shrink-0"
                                  : "text-gray-400 shrink-0"
                              }
                            >
                              {p.status}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {step.args && Object.keys(step.args).length > 0 && (
                    <div>
                      <span className="text-[10px] text-gray-500 uppercase font-bold tracking-wider">
                        Arguments Dispatched:
                      </span>
                      <pre className="p-2 rounded bg-surface-base border border-surface-border text-[11px] text-brand-300 overflow-x-auto mt-1">
                        {JSON.stringify(step.args, null, 2)}
                      </pre>
                    </div>
                  )}

                  {step.output !== undefined && step.output !== null && (
                    <div>
                      <span className="text-[10px] text-gray-500 uppercase font-bold tracking-wider">
                        Raw Tool Output (Payload):
                      </span>
                      <pre className="p-2 rounded bg-surface-base border border-surface-border text-[11px] text-emerald-300/90 overflow-x-auto max-h-48 mt-1">
                        {typeof step.output === "object"
                          ? JSON.stringify(step.output, null, 2)
                          : String(step.output)}
                      </pre>
                    </div>
                  )}

                  {step.alerts && step.alerts.length > 0 && (
                    <div>
                      <span className="text-[10px] text-red-400 uppercase font-bold tracking-wider">
                        Safety Alerts ({step.alerts.length}):
                      </span>
                      <div className="flex flex-col space-y-1 mt-1">
                        {step.alerts.map((a, aIdx) => (
                          <div
                            key={aIdx}
                            className="p-2 rounded bg-red-950/30 border border-red-500/30 text-[11px] text-red-300"
                          >
                            [{a.severity}] {a.metric}: {String(a.observed_value)} (threshold:{" "}
                            {String(a.threshold)}) — {a.message}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
