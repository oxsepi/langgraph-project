import React, { useMemo, useState } from "react";
import { ShieldCheck, ShieldAlert, Check, X, Clock, AlertCircle, Loader2 } from "lucide-react";
import { EndpointItem, CreateEndpointRulePayload } from "../../types/workspace";
import { RuleOperator, RuleProposalSpec, RuleSeverity } from "../../utils/chartParser";

interface RuleProposalCardProps {
  proposal: RuleProposalSpec;
  endpoints: EndpointItem[];
  onApprove: (endpointId: string, payload: CreateEndpointRulePayload) => Promise<void>;
}

export const RuleProposalCard: React.FC<RuleProposalCardProps> = ({
  proposal,
  endpoints,
  onApprove,
}) => {
  const initialEndpointId = useMemo(() => {
    if (proposal.endpoint_operation_key) {
      const target = proposal.endpoint_operation_key.toLowerCase();
      const exact = endpoints.find((ep) => ep.operation_key.toLowerCase() === target);
      if (exact) return exact.id;
      const partial = endpoints.find(
        (ep) =>
          ep.operation_key.toLowerCase().includes(target) ||
          ep.name.toLowerCase().includes(target)
      );
      if (partial) return partial.id;
    }
    const enabled = endpoints.find((ep) => ep.is_enabled);
    return enabled?.id || endpoints[0]?.id || "";
  }, [endpoints, proposal.endpoint_operation_key]);

  const [endpointId, setEndpointId] = useState(initialEndpointId);
  const [name, setName] = useState(proposal.name || `${proposal.source_path} monitor`);
  const [sourcePath, setSourcePath] = useState(proposal.source_path);
  const [operator, setOperator] = useState<RuleOperator>(proposal.operator);
  const [thresholdVal, setThresholdVal] = useState(
    Array.isArray(proposal.threshold) ? String(proposal.threshold[0]) : String(proposal.threshold)
  );
  const [thresholdMaxVal, setThresholdMaxVal] = useState(
    Array.isArray(proposal.threshold) ? String(proposal.threshold[1]) : ""
  );
  const [severity, setSeverity] = useState<RuleSeverity>(proposal.severity);
  const [unit, setUnit] = useState(proposal.unit || "");
  const [message, setMessage] = useState(proposal.message);
  const [monitorEnabled, setMonitorEnabled] = useState(proposal.monitor_enabled);
  const [intervalSec, setIntervalSec] = useState(String(proposal.monitor_interval_seconds || 30));
  const [paramsJson, setParamsJson] = useState(
    Object.keys(proposal.monitor_parameters || {}).length > 0
      ? JSON.stringify(proposal.monitor_parameters)
      : "{}"
  );

  const [status, setStatus] = useState<"pending" | "saving" | "approved" | "dismissed">("pending");
  const [error, setError] = useState<string | null>(null);

  if (status === "dismissed") {
    return null;
  }

  if (status === "approved") {
    const ep = endpoints.find((e) => e.id === endpointId);
    return (
      <div className="my-3 p-4 rounded-xl border border-emerald-500/40 bg-emerald-950/30 font-mono flex items-center justify-between gap-3">
        <div className="flex items-center space-x-3">
          <ShieldCheck className="w-5 h-5 text-emerald-400 shrink-0" />
          <div>
            <div className="text-xs font-bold text-emerald-300 uppercase tracking-wider">
              Deterministic Rule Approved & Activated
            </div>
            <div className="text-[11px] text-gray-300 mt-0.5">
              {ep ? `${ep.operation_key} · ` : ""}
              <span className="text-white font-semibold">{sourcePath}</span> {operator}{" "}
              <span className="text-white font-semibold">
                {operator === "between" ? `[${thresholdVal}, ${thresholdMaxVal}]` : thresholdVal}
              </span>
              {monitorEnabled ? ` · Polling every ${Math.max(10, Number(intervalSec) || 30)}s` : ""}
            </div>
          </div>
        </div>
        <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-bold">
          ACTIVE
        </span>
      </div>
    );
  }

  const handleApprove = async () => {
    setError(null);
    if (!endpointId) {
      setError("Please select a target endpoint first.");
      return;
    }
    if (!sourcePath.trim()) {
      setError("JSON field path (source_path) is required.");
      return;
    }

    let parsedThreshold: number | number[];
    if (operator === "between") {
      const lo = Number(thresholdVal);
      const hi = Number(thresholdMaxVal);
      if (!Number.isFinite(lo) || !Number.isFinite(hi)) {
        setError("Enter valid numeric min and max thresholds for 'between'.");
        return;
      }
      parsedThreshold = [lo, hi];
    } else {
      const n = Number(thresholdVal);
      if (!Number.isFinite(n)) {
        setError("Threshold must be a valid number.");
        return;
      }
      parsedThreshold = n;
    }

    let parsedParams: Record<string, unknown> = {};
    if (paramsJson.trim()) {
      try {
        const obj = JSON.parse(paramsJson);
        if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
          setError("Monitor parameters must be a valid JSON object (e.g. {\"sessionId\": 47}).");
          return;
        }
        parsedParams = obj as Record<string, unknown>;
      } catch {
        setError("Monitor parameters must be valid JSON.");
        return;
      }
    }

    const cleanInterval = Math.max(10, Math.round(Number(intervalSec) || 30));
    const payload: CreateEndpointRulePayload = {
      source_path: sourcePath.trim(),
      operator,
      threshold: parsedThreshold,
      severity,
      message: message.trim() || `Rule triggered on ${sourcePath.trim()}`,
      name: name.trim() || undefined,
      unit: unit.trim() || undefined,
      monitor_enabled: monitorEnabled,
      monitor_interval_seconds: monitorEnabled ? cleanInterval : undefined,
      monitor_parameters: parsedParams,
    };

    setStatus("saving");
    try {
      await onApprove(endpointId, payload);
      setStatus("approved");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to activate rule.");
      setStatus("pending");
    }
  };

  return (
    <div className="my-3 p-4 rounded-xl border border-amber-500/40 bg-amber-950/20 font-mono space-y-3.5">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-amber-500/20 pb-2.5">
        <div className="flex items-center space-x-2.5">
          <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0" />
          <div>
            <div className="text-xs font-bold text-amber-300 uppercase tracking-wider">
              Human Approval Required · Deterministic Rule Proposal
            </div>
            <div className="text-[11px] text-gray-400">
              Review or adjust the parameters below before activating deterministic monitoring.
            </div>
          </div>
        </div>
        <span className="text-[10px] px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30 font-bold shrink-0">
          PENDING APPROVAL
        </span>
      </div>

      {error && (
        <div className="p-2.5 rounded-lg bg-red-950/40 border border-red-500/40 text-red-300 text-[11px] flex items-center space-x-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0 text-red-400" />
          <span>{error}</span>
        </div>
      )}

      {/* Editable Proposal Fields */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
        <div>
          <label className="block text-[10px] text-gray-400 uppercase mb-1">Target Endpoint</label>
          <select
            value={endpointId}
            onChange={(e) => setEndpointId(e.target.value)}
            className="w-full bg-surface-base rounded-lg border border-surface-border px-2.5 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
          >
            {endpoints.length === 0 ? (
              <option value="">No endpoints configured in workspace</option>
            ) : (
              endpoints.map((ep) => (
                <option key={ep.id} value={ep.id}>
                  {ep.operation_key} ({ep.http_method} {ep.path})
                </option>
              ))
            )}
          </select>
        </div>

        <div>
          <label className="block text-[10px] text-gray-400 uppercase mb-1">Rule Name</label>
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full bg-surface-base rounded-lg border border-surface-border px-2.5 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
          />
        </div>

        <div>
          <label className="block text-[10px] text-gray-400 uppercase mb-1">
            JSON Field Path (source_path)
          </label>
          <input
            type="text"
            value={sourcePath}
            onChange={(e) => setSourcePath(e.target.value)}
            placeholder="e.g. rop or standpipe_pressure"
            className="w-full bg-surface-base rounded-lg border border-surface-border px-2.5 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
          />
        </div>

        <div className="grid grid-cols-3 gap-2">
          <div>
            <label className="block text-[10px] text-gray-400 uppercase mb-1">Operator</label>
            <select
              value={operator}
              onChange={(e) => setOperator(e.target.value as RuleOperator)}
              className="w-full bg-surface-base rounded-lg border border-surface-border px-2 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
            >
              <option value=">">&gt;</option>
              <option value=">=">&gt;=</option>
              <option value="<">&lt;</option>
              <option value="<=">&lt;=</option>
              <option value="==">==</option>
              <option value="!=">!=</option>
              <option value="between">between</option>
            </select>
          </div>
          <div>
            <label className="block text-[10px] text-gray-400 uppercase mb-1">
              {operator === "between" ? "Min" : "Threshold"}
            </label>
            <input
              type="number"
              step="any"
              value={thresholdVal}
              onChange={(e) => setThresholdVal(e.target.value)}
              className="w-full bg-surface-base rounded-lg border border-surface-border px-2 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
            />
          </div>
          {operator === "between" ? (
            <div>
              <label className="block text-[10px] text-gray-400 uppercase mb-1">Max</label>
              <input
                type="number"
                step="any"
                value={thresholdMaxVal}
                onChange={(e) => setThresholdMaxVal(e.target.value)}
                className="w-full bg-surface-base rounded-lg border border-surface-border px-2 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
              />
            </div>
          ) : (
            <div>
              <label className="block text-[10px] text-gray-400 uppercase mb-1">Unit</label>
              <input
                type="text"
                value={unit}
                onChange={(e) => setUnit(e.target.value)}
                placeholder="psi, m/h..."
                className="w-full bg-surface-base rounded-lg border border-surface-border px-2 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
              />
            </div>
          )}
        </div>

        <div>
          <label className="block text-[10px] text-gray-400 uppercase mb-1">Severity</label>
          <select
            value={severity}
            onChange={(e) => setSeverity(e.target.value as RuleSeverity)}
            className="w-full bg-surface-base rounded-lg border border-surface-border px-2.5 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
          >
            <option value="INFO">INFO</option>
            <option value="WARNING">WARNING</option>
            <option value="CRITICAL">CRITICAL</option>
          </select>
        </div>

        <div>
          <label className="block text-[10px] text-gray-400 uppercase mb-1">Alert Message</label>
          <input
            type="text"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            className="w-full bg-surface-base rounded-lg border border-surface-border px-2.5 py-2 text-xs text-white focus:outline-none focus:border-brand-500"
          />
        </div>
      </div>

      {/* Scheduled Background Monitoring Row */}
      <div className="p-3 rounded-lg bg-surface-base/60 border border-surface-border flex flex-col md:flex-row md:items-center justify-between gap-3">
        <label className="flex items-center space-x-2 text-xs text-gray-200 cursor-pointer shrink-0">
          <input
            type="checkbox"
            checked={monitorEnabled}
            onChange={(e) => setMonitorEnabled(e.target.checked)}
            className="rounded border-surface-border bg-surface-base text-brand-500"
          />
          <Clock className="w-3.5 h-3.5 text-brand-400" />
          <span>Enable Background Polling</span>
        </label>

        {monitorEnabled && (
          <div className="flex flex-wrap items-center gap-2 flex-1 justify-end">
            <div className="flex items-center space-x-1.5">
              <span className="text-[10px] text-gray-400 uppercase">Every (s):</span>
              <input
                type="number"
                min={10}
                value={intervalSec}
                onChange={(e) => setIntervalSec(e.target.value)}
                className="w-20 bg-surface-base rounded border border-surface-border px-2 py-1 text-xs text-white focus:outline-none focus:border-brand-500"
              />
            </div>
            <div className="flex items-center space-x-1.5 flex-1 min-w-[180px] max-w-xs">
              <span className="text-[10px] text-gray-400 uppercase shrink-0">Params:</span>
              <input
                type="text"
                value={paramsJson}
                onChange={(e) => setParamsJson(e.target.value)}
                placeholder='{"sessionId": 47}'
                className="w-full bg-surface-base rounded border border-surface-border px-2 py-1 text-xs text-white focus:outline-none focus:border-brand-500"
              />
            </div>
          </div>
        )}
      </div>

      {/* Action Buttons */}
      <div className="flex items-center justify-end space-x-2 pt-1">
        <button
          type="button"
          onClick={() => setStatus("dismissed")}
          disabled={status === "saving"}
          className="tactile-btn px-3 py-1.5 rounded-lg border border-surface-border text-xs text-gray-400 hover:text-white flex items-center space-x-1 cursor-pointer disabled:opacity-40"
        >
          <X className="w-3.5 h-3.5" />
          <span>Dismiss</span>
        </button>
        <button
          type="button"
          onClick={handleApprove}
          disabled={status === "saving" || endpoints.length === 0}
          className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold flex items-center space-x-1.5 cursor-pointer disabled:opacity-40 transition-colors"
        >
          {status === "saving" ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span>Activating...</span>
            </>
          ) : (
            <>
              <Check className="w-3.5 h-3.5" />
              <span>Approve & Activate Rule</span>
            </>
          )}
        </button>
      </div>
    </div>
  );
};
