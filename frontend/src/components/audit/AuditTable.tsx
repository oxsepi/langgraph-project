import React, { useState } from "react";
import { AuditEventItem, AgentRunItem } from "../../types/rules";
import {
  ShieldAlert,
  ChevronDown,
  ChevronRight,
  Database,
  RefreshCw,
  SlidersHorizontal,
} from "lucide-react";

interface AuditTableProps {
  auditEvents: AuditEventItem[];
  agentRuns: AgentRunItem[];
  onRefresh: () => void;
  isRefreshing: boolean;
}

export const AuditTable: React.FC<AuditTableProps> = ({
  auditEvents,
  agentRuns,
  onRefresh,
  isRefreshing,
}) => {
  const [subTab, setSubTab] = useState<"audit" | "runs">("audit");
  const [selectedSeverity, setSelectedSeverity] = useState<string>("ALL");
  const [expandedRows, setExpandedRows] = useState<Record<string, boolean>>({});

  const toggleRow = (id: string) => {
    setExpandedRows((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const filteredEvents =
    selectedSeverity === "ALL"
      ? auditEvents
      : auditEvents.filter(
          (e) => e.severity.toUpperCase() === selectedSeverity.toUpperCase()
        );

  return (
    <div className="flex flex-col space-y-4">
      {/* Sub Navigation & Header */}
      <div className="tactile-convex p-4 rounded-xl border border-surface-border flex items-center justify-between">
        <div className="flex items-center space-x-3">
          <button
            type="button"
            onClick={() => setSubTab("audit")}
            className={`px-3 py-1.5 rounded-lg text-xs font-mono font-bold transition-all cursor-pointer ${
              subTab === "audit"
                ? "tactile-btn-active text-brand-300 border border-brand-500/40"
                : "tactile-btn text-gray-400 hover:text-white border border-surface-border"
            }`}
          >
            Audit Events ({auditEvents.length})
          </button>
          <button
            type="button"
            onClick={() => setSubTab("runs")}
            className={`px-3 py-1.5 rounded-lg text-xs font-mono font-bold transition-all cursor-pointer ${
              subTab === "runs"
                ? "tactile-btn-active text-brand-300 border border-brand-500/40"
                : "tactile-btn text-gray-400 hover:text-white border border-surface-border"
            }`}
          >
            Agent Runs History ({agentRuns.length})
          </button>
        </div>

        <div className="flex items-center space-x-3 text-xs font-mono">
          {subTab === "audit" && (
            <div className="flex items-center space-x-1.5">
              <SlidersHorizontal className="w-3.5 h-3.5 text-gray-500" />
              <div className="flex items-center space-x-1">
                {["ALL", "CRITICAL", "WARNING", "INFO"].map((sev) => (
                  <button
                    key={sev}
                    onClick={() => setSelectedSeverity(sev)}
                    className={`px-2 py-0.5 rounded text-[10px] font-mono cursor-pointer transition-all ${
                      selectedSeverity === sev
                        ? "bg-brand-500/20 text-brand-300 border border-brand-500/40 font-bold"
                        : "tactile-concave-sm text-gray-400 border border-surface-border"
                    }`}
                  >
                    {sev}
                  </button>
                ))}
              </div>
            </div>
          )}

          <button
            type="button"
            onClick={onRefresh}
            disabled={isRefreshing}
            className="tactile-btn p-1.5 rounded-lg border border-surface-border text-gray-400 hover:text-white cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? "animate-spin text-brand-400" : ""}`} />
          </button>
        </div>
      </div>

      {/* Sub Tab: Audit Events Table */}
      {subTab === "audit" && (
        <div className="tactile-convex rounded-xl border border-surface-border overflow-hidden">
          {filteredEvents.length === 0 ? (
            <div className="p-8 text-center text-xs font-mono text-gray-500 flex flex-col items-center justify-center space-y-2">
              <ShieldAlert className="w-8 h-8 text-gray-600" />
              <p>No audit trail events found matching the selected criteria.</p>
              <p className="text-[11px] text-gray-600">
                Critical safety violations and configuration mutations are permanently logged here.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-surface-border text-xs font-mono">
              {filteredEvents.map((event) => {
                const isExpanded = !!expandedRows[event.id];
                const isCritical = event.severity.toUpperCase() === "CRITICAL";

                return (
                  <div key={event.id} className="p-3.5 hover:bg-surface-card/40 transition-all">
                    <div
                      onClick={() => toggleRow(event.id)}
                      className="flex items-center justify-between cursor-pointer select-none"
                    >
                      <div className="flex items-center space-x-3">
                        <span
                          className={`text-[10px] px-2 py-0.5 rounded font-bold uppercase ${
                            isCritical
                              ? "bg-red-500/20 text-red-300 border border-red-500/40 glow-red"
                              : "bg-amber-500/20 text-amber-300 border border-amber-500/40"
                          }`}
                        >
                          {event.severity}
                        </span>
                        <span className="font-bold text-white tracking-wide">
                          {event.action}
                        </span>
                        <span className="text-gray-500 text-[11px]">
                          [{event.actor_type}] • {event.event_category}
                        </span>
                      </div>

                      <div className="flex items-center space-x-3 text-gray-500 text-[11px]">
                        <span>{new Date(event.created_at).toLocaleString()}</span>
                        {isExpanded ? (
                          <ChevronDown className="w-4 h-4 text-gray-400" />
                        ) : (
                          <ChevronRight className="w-4 h-4 text-gray-400" />
                        )}
                      </div>
                    </div>

                    {isExpanded && (
                      <div className="mt-3 p-3 rounded-lg bg-surface-base border border-surface-border">
                        <span className="text-[10px] text-gray-500 uppercase font-bold block mb-1">
                          Audit Payload & Intercept Telemetry:
                        </span>
                        <pre className="text-[11px] text-gray-300 overflow-x-auto">
                          {JSON.stringify(event.details, null, 2)}
                        </pre>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Sub Tab: Agent Runs Table */}
      {subTab === "runs" && (
        <div className="tactile-convex rounded-xl border border-surface-border overflow-hidden">
          {agentRuns.length === 0 ? (
            <div className="p-8 text-center text-xs font-mono text-gray-500 flex flex-col items-center justify-center space-y-2">
              <Database className="w-8 h-8 text-gray-600" />
              <p>No previous agent run sessions recorded in database.</p>
              <p className="text-[11px] text-gray-600">
                Execute a prompt from the Operations Mission Deck to log runs in PostgreSQL.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-surface-border text-xs font-mono">
              {agentRuns.map((run) => (
                <div key={run.id} className="p-3.5 hover:bg-surface-card/40 transition-all flex flex-col space-y-2">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center space-x-2">
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded font-bold uppercase ${
                          run.status === "completed"
                            ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                            : run.status === "failed" || run.status === "blocked_by_guard"
                            ? "bg-red-500/20 text-red-300 border border-red-500/40"
                            : "bg-brand-500/20 text-brand-300 border border-brand-500/40"
                        }`}
                      >
                        {run.status}
                      </span>
                      <span className="text-white font-semibold truncate max-w-md">
                        "{run.prompt}"
                      </span>
                    </div>

                    <div className="flex items-center space-x-3 text-gray-500 text-[11px]">
                      <span>{run.total_steps} Steps</span>
                      {typeof run.latency_ms === "number" && (
                        <span>{run.latency_ms.toFixed(0)} ms</span>
                      )}
                      <span>{new Date(run.created_at).toLocaleString()}</span>
                    </div>
                  </div>

                  {run.final_response && (
                    <p className="text-gray-400 text-[11px] truncate pl-2 border-l border-surface-border">
                      {run.final_response}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
