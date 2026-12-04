import React, { useState } from "react";
import {
  Brain,
  Wrench,
  Database,
  CheckCircle2,
  AlertOctagon,
  ChevronDown,
  ChevronRight,
  ShieldAlert,
  Loader2,
  Clock,
} from "lucide-react";
import { SafetyAlert } from "../../types/rules";

export interface ExecutionTraceStep {
  id: string;
  index: number;
  type: "start" | "ai_thought" | "tool_call" | "tool_result" | "completed" | "error";
  title: string;
  detail?: string;
  toolName?: string;
  args?: Record<string, unknown>;
  output?: Record<string, unknown> | string | null;
  alerts?: SafetyAlert[];
  hasCriticalViolation?: boolean;
  timestamp: string;
}

interface LiveExecutionStepperProps {
  steps: ExecutionTraceStep[];
  isStreaming: boolean;
}

export const LiveExecutionStepper: React.FC<LiveExecutionStepperProps> = ({
  steps,
  isStreaming,
}) => {
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});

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
            {steps.length} Steps Logged
          </span>
        </div>

        {isStreaming && (
          <div className="flex items-center space-x-2 text-xs font-mono text-brand-400">
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
            <span>Streaming Live Nodes...</span>
          </div>
        )}
      </div>

      {/* Steps Flow */}
      <div className="flex flex-col space-y-3">
        {steps.map((step, idx) => {
          const isExpanded = !!expandedSteps[step.id];
          const isLatest = idx === steps.length - 1;

          return (
            <div
              key={step.id}
              className={`rounded-lg border transition-all ${
                step.type === "error"
                  ? "bg-red-950/20 border-red-500/40"
                  : step.hasCriticalViolation
                  ? "bg-red-950/20 border-red-500/40"
                  : isLatest && isStreaming
                  ? "bg-brand-950/20 border-brand-500/40"
                  : "tactile-convex-sm border-surface-border"
              }`}
            >
              {/* Step Header Summary */}
              <div
                onClick={() => toggleExpand(step.id)}
                className="p-3 flex items-center justify-between cursor-pointer select-none"
              >
                <div className="flex items-center space-x-3">
                  {/* Step Index Badge */}
                  <span className="w-6 h-6 rounded-md tactile-concave text-[10px] font-mono font-bold flex items-center justify-center text-gray-300 border border-surface-border">
                    {String(step.index).padStart(2, "0")}
                  </span>

                  {/* Step Node Icon */}
                  <div className="text-gray-400">
                    {step.type === "ai_thought" && <Brain className="w-4 h-4 text-purple-400" />}
                    {step.type === "tool_call" && <Wrench className="w-4 h-4 text-brand-400" />}
                    {step.type === "tool_result" && <Database className="w-4 h-4 text-emerald-400" />}
                    {step.type === "completed" && <CheckCircle2 className="w-4 h-4 text-emerald-400" />}
                    {step.type === "error" && <AlertOctagon className="w-4 h-4 text-red-400" />}
                    {step.type === "start" && <Clock className="w-4 h-4 text-gray-400" />}
                  </div>

                  {/* Step Title & Node Tag */}
                  <div className="flex items-center space-x-2">
                    <span className="text-xs font-mono font-semibold text-white">
                      {step.title}
                    </span>
                    {step.toolName && (
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-brand-500/10 text-brand-300 border border-brand-500/30">
                        {step.toolName}
                      </span>
                    )}
                    {step.hasCriticalViolation && (
                      <span className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-red-500/20 text-red-400 border border-red-500/40 flex items-center space-x-1">
                        <ShieldAlert className="w-3 h-3" />
                        <span>VIOLATION</span>
                      </span>
                    )}
                  </div>
                </div>

                {/* Right: Timestamp & Accordion Toggle */}
                <div className="flex items-center space-x-3 text-xs font-mono text-gray-500">
                  <span>{step.timestamp}</span>
                  {(step.args || step.output || step.detail) && (
                    <button className="text-gray-400 hover:text-white">
                      {isExpanded ? (
                        <ChevronDown className="w-4 h-4" />
                      ) : (
                        <ChevronRight className="w-4 h-4" />
                      )}
                    </button>
                  )}
                </div>
              </div>

              {/* Step Expanded Content (Details, Args, Raw Output) */}
              {isExpanded && (
                <div className="px-3 pb-3 pt-1 border-t border-surface-border/50 text-xs font-mono flex flex-col space-y-2">
                  {step.detail && (
                    <div className="p-2.5 rounded bg-surface-base border border-surface-border text-gray-300 whitespace-pre-wrap">
                      {step.detail}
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
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
