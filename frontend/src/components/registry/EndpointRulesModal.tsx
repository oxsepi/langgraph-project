import React, { useState, useEffect, useCallback } from "react";
import {
  X,
  ShieldAlert,
  Plus,
  Trash2,
  Play,
  Loader2,
  AlertCircle,
  CheckCircle2,
  Radar,
} from "lucide-react";
import {
  EndpointItem,
  EndpointRuleItem,
  CreateEndpointRulePayload,
  TestEndpointRuleResponse,
  EndpointParameterItem,
  DiscoveredPathItem,
} from "../../types/workspace";
import {
  fetchEndpointRules,
  createEndpointRule,
  deleteSafetyRule,
  testEndpointRule,
  fetchEndpointParameters,
  discoverEndpointPaths,
} from "../../api/client";

interface EndpointRulesModalProps {
  isOpen: boolean;
  onClose: () => void;
  endpoint: EndpointItem | null;
  onRulesChanged?: () => void;
}

export const EndpointRulesModal: React.FC<EndpointRulesModalProps> = ({
  isOpen,
  onClose,
  endpoint,
  onRulesChanged,
}) => {
  const [rules, setRules] = useState<EndpointRuleItem[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // New rule form state
  const [sourcePath, setSourcePath] = useState("");
  const [operator, setOperator] = useState(">");
  const [thresholdText, setThresholdText] = useState("");
  const [thresholdMaxText, setThresholdMaxText] = useState("");
  const [severity, setSeverity] = useState<"INFO" | "WARNING" | "CRITICAL">("WARNING");
  const [message, setMessage] = useState("");
  const [sourceUnit, setSourceUnit] = useState("");
  const [targetUnit, setTargetUnit] = useState("");
  const [whenPath, setWhenPath] = useState("");
  const [whenEquals, setWhenEquals] = useState("");
  const [enableTimer, setEnableTimer] = useState(false);
  const [timerSeconds, setTimerSeconds] = useState("60");
  const [isSaving, setIsSaving] = useState(false);

  // Dry-run tester state
  const [sampleJsonText, setSampleJsonText] = useState('{\n  "data": {\n    "value": 100\n  }\n}');
  const [isTesting, setIsTesting] = useState(false);
  const [testResult, setTestResult] = useState<TestEndpointRuleResponse | null>(null);

  // Live Path Discovery state
  const [endpointParams, setEndpointParams] = useState<EndpointParameterItem[]>([]);
  const [probeParamValues, setProbeParamValues] = useState<Record<string, string>>({});
  const [discoveredPaths, setDiscoveredPaths] = useState<DiscoveredPathItem[]>([]);
  const [isDiscovering, setIsDiscovering] = useState(false);
  const [discoverError, setDiscoverError] = useState<string | null>(null);

  const loadRules = useCallback(async () => {
    if (!endpoint) return;
    setIsLoading(true);
    setError(null);
    try {
      const [rulesData, paramsData] = await Promise.all([
        fetchEndpointRules(endpoint.id),
        fetchEndpointParameters(endpoint.id).catch(() => []),
      ]);
      setRules(rulesData);
      setEndpointParams(paramsData);
      const defaults: Record<string, string> = {};
      for (const p of paramsData) {
        if (p.default_value !== undefined && p.default_value !== null) {
          defaults[p.name] = String(p.default_value);
        }
      }
      setProbeParamValues(defaults);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load endpoint rules.");
    } finally {
      setIsLoading(false);
    }
  }, [endpoint]);

  useEffect(() => {
    if (isOpen && endpoint) {
      loadRules();
      setTestResult(null);
      setDiscoveredPaths([]);
      setDiscoverError(null);
    }
  }, [isOpen, endpoint, loadRules]);

  if (!isOpen || !endpoint) return null;

  const handleDiscoverPaths = async () => {
    setDiscoverError(null);
    setIsDiscovering(true);
    try {
      const typedParams: Record<string, unknown> = {};
      for (const p of endpointParams) {
        const raw = probeParamValues[p.name];
        if (raw === undefined || raw.trim() === "") continue;
        if (p.data_type === "integer") {
          typedParams[p.name] = parseInt(raw, 10);
        } else if (p.data_type === "number") {
          typedParams[p.name] = Number(raw);
        } else if (p.data_type === "boolean") {
          typedParams[p.name] = raw.trim().toLowerCase() === "true";
        } else {
          typedParams[p.name] = raw.trim();
        }
      }

      const res = await discoverEndpointPaths(endpoint.id, typedParams);
      if (res.error) {
        setDiscoverError(res.error);
      }
      if (res.sample_payload !== undefined && res.sample_payload !== null) {
        setSampleJsonText(JSON.stringify(res.sample_payload, null, 2));
      }
      setDiscoveredPaths(res.paths || []);
    } catch (err: unknown) {
      setDiscoverError(err instanceof Error ? err.message : "Failed to probe endpoint.");
    } finally {
      setIsDiscovering(false);
    }
  };

  const parseThresholdValue = (): unknown => {
    const parseScalar = (raw: string): unknown => {
      const trimmed = raw.trim();
      if (trimmed === "true") return true;
      if (trimmed === "false") return false;
      const num = Number(trimmed);
      if (trimmed !== "" && !Number.isNaN(num)) return num;
      return trimmed;
    };

    if (operator === "between" || operator === "outside") {
      return [parseScalar(thresholdText), parseScalar(thresholdMaxText)];
    }
    return parseScalar(thresholdText);
  };

  const handleTestDryRun = async () => {
    setError(null);
    setTestResult(null);
    if (!sourcePath.trim() || !thresholdText.trim()) {
      setError("Enter both JSON Path and Threshold before running a dry-run test.");
      return;
    }

    let parsedSample: unknown;
    try {
      parsedSample = JSON.parse(sampleJsonText);
    } catch {
      setError("Sample payload must be valid JSON.");
      return;
    }

    setIsTesting(true);
    try {
      const res = await testEndpointRule(endpoint.id, {
        sample_payload: parsedSample,
        source_path: sourcePath.trim(),
        operator,
        threshold: parseThresholdValue(),
        severity,
        message: message.trim() || `Rule triggered on ${sourcePath.trim()}`,
        source_unit: sourceUnit.trim() || undefined,
        unit: targetUnit.trim() || undefined,
        when_path: whenPath.trim() || undefined,
        when_equals: whenPath.trim() ? whenEquals.trim() : undefined,
      });
      setTestResult(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Dry-run test failed.");
    } finally {
      setIsTesting(false);
    }
  };

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!sourcePath.trim() || !thresholdText.trim() || !message.trim()) {
      setError("JSON Path, Threshold, and Alert Message are required.");
      return;
    }

    const buildTypedProbeParams = (): Record<string, unknown> => {
      const typed: Record<string, unknown> = {};
      for (const p of endpointParams) {
        const raw = probeParamValues[p.name];
        if (raw === undefined || raw.trim() === "") continue;
        if (p.data_type === "integer") {
          typed[p.name] = parseInt(raw, 10);
        } else if (p.data_type === "number") {
          typed[p.name] = Number(raw);
        } else if (p.data_type === "boolean") {
          typed[p.name] = raw.trim().toLowerCase() === "true";
        } else {
          typed[p.name] = raw.trim();
        }
      }
      return typed;
    };

    const parsedInterval = enableTimer ? Math.max(10, parseInt(timerSeconds, 10) || 60) : undefined;
    const monitorParams = enableTimer ? buildTypedProbeParams() : undefined;

    const payload: CreateEndpointRulePayload = {
      source_path: sourcePath.trim(),
      operator,
      threshold: parseThresholdValue(),
      severity,
      message: message.trim(),
      source_unit: sourceUnit.trim() || undefined,
      unit: targetUnit.trim() || undefined,
      when_path: whenPath.trim() || undefined,
      when_equals: whenPath.trim() ? whenEquals.trim() : undefined,
      monitor_interval_seconds: parsedInterval,
      monitor_parameters: monitorParams && Object.keys(monitorParams).length > 0 ? monitorParams : undefined,
      monitor_enabled: enableTimer,
    };

    setIsSaving(true);
    try {
      await createEndpointRule(endpoint.id, payload);
      setSourcePath("");
      setThresholdText("");
      setThresholdMaxText("");
      setMessage("");
      setSourceUnit("");
      setTargetUnit("");
      setWhenPath("");
      setWhenEquals("");
      setEnableTimer(false);
      setTimerSeconds("60");
      setTestResult(null);
      await loadRules();
      onRulesChanged?.();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save rule.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteRule = async (metricKey: string, ruleId: string) => {
    setError(null);
    try {
      await deleteSafetyRule(metricKey, ruleId);
      await loadRules();
      onRulesChanged?.();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to delete rule.");
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
      <div className="tactile-convex w-full max-w-3xl rounded-2xl border border-surface-border shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="px-6 py-4 border-b border-surface-border flex items-center justify-between bg-surface-card/40">
          <div className="flex items-center space-x-3">
            <div className="w-8 h-8 rounded-lg tactile-concave flex items-center justify-center text-amber-400 border border-amber-500/30">
              <ShieldAlert className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-white font-mono uppercase tracking-wider">
                Dynamic Deterministic Rules
              </h3>
              <p className="text-[11px] font-mono text-gray-400">
                Endpoint: <span className="text-brand-300">{endpoint.operation_key}</span> · {endpoint.http_method} {endpoint.path}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-gray-400 hover:text-white p-1 rounded-lg"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="p-6 overflow-y-auto flex-1 flex flex-col space-y-5 font-mono">
          {error && (
            <div className="p-3 rounded-lg bg-red-950/30 border border-red-500/40 text-red-300 text-xs flex items-center space-x-2">
              <AlertCircle className="w-4 h-4 shrink-0 text-red-400" />
              <span>{error}</span>
            </div>
          )}

          {/* Existing Rules List */}
          <div>
            <h4 className="text-[11px] font-bold text-gray-400 uppercase tracking-wider mb-2">
              Active Rules on This Endpoint ({rules.length})
            </h4>
            {isLoading ? (
              <div className="text-xs text-gray-400 flex items-center space-x-2 py-2">
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Loading rules...</span>
              </div>
            ) : rules.length === 0 ? (
              <div className="p-3 rounded-lg bg-surface-base border border-surface-border text-xs text-gray-500">
                No endpoint-scoped rules configured yet. Add one below targeting any JSON path in this endpoint's response.
              </div>
            ) : (
              <div className="space-y-2">
                {rules.map((r) => (
                  <div
                    key={r.rule_id}
                    className="p-3 rounded-lg bg-surface-base border border-surface-border flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center flex-wrap gap-2 text-xs">
                        <span className="text-brand-300 font-bold">{r.source_path}</span>
                        <span className="text-white">
                          {r.operator} {JSON.stringify(r.threshold)}
                          {r.unit ? ` ${r.unit}` : ""}
                        </span>
                        {r.when_path && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-purple-500/15 text-purple-300 border border-purple-500/30">
                            when {r.when_path} == {String(r.when_equals)}
                          </span>
                        )}
                        {r.monitor_interval_seconds && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                            {r.monitor_enabled ? `Every ${r.monitor_interval_seconds}s` : `Paused (${r.monitor_interval_seconds}s)`}
                          </span>
                        )}
                        {r.source_unit && r.unit && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-cyan-500/10 text-cyan-300 border border-cyan-500/30">
                            {r.source_unit} → {r.unit}
                          </span>
                        )}
                        <span
                          className={`text-[10px] px-1.5 py-0.5 rounded font-bold ${
                            r.severity === "CRITICAL"
                              ? "bg-red-500/20 text-red-400 border border-red-500/40"
                              : r.severity === "WARNING"
                              ? "bg-amber-500/20 text-amber-400 border border-amber-500/40"
                              : "bg-blue-500/20 text-blue-300 border border-blue-500/40"
                          }`}
                        >
                          {r.severity}
                        </span>
                      </div>
                      <p className="text-[11px] text-gray-400 mt-1">{r.message}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDeleteRule(r.metric_key, r.rule_id)}
                      className="p-1.5 rounded hover:bg-red-500/10 text-gray-500 hover:text-red-400 shrink-0"
                      title="Delete Rule"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Live Path Discovery Box */}
          <div className="p-4 rounded-xl bg-surface-card/30 border border-cyan-500/30 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h4 className="text-[11px] font-bold text-cyan-300 uppercase tracking-wider flex items-center space-x-1.5">
                <Radar className="w-3.5 h-3.5 text-cyan-400" />
                <span>Auto-Discover JSON Paths (Live Probe)</span>
              </h4>
              <button
                type="button"
                onClick={handleDiscoverPaths}
                disabled={isDiscovering}
                className="tactile-btn px-3 py-1.5 rounded-lg text-[11px] font-bold text-cyan-200 bg-cyan-500/15 border border-cyan-500/40 hover:text-white flex items-center space-x-1.5"
              >
                {isDiscovering ? <Loader2 className="w-3 h-3 animate-spin" /> : <Radar className="w-3 h-3" />}
                <span>Fetch &amp; Discover Paths</span>
              </button>
            </div>

            {endpointParams.length > 0 && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {endpointParams.map((p) => (
                  <div key={p.name}>
                    <label className="block text-[10px] text-gray-400 mb-0.5">
                      {p.name} ({p.data_type}){p.is_required ? " *" : ""}
                    </label>
                    <input
                      type="text"
                      value={probeParamValues[p.name] ?? ""}
                      onChange={(e) =>
                        setProbeParamValues((prev) => ({ ...prev, [p.name]: e.target.value }))
                      }
                      placeholder={p.description || `Sample ${p.name}`}
                      className="w-full px-2.5 py-1.5 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                    />
                  </div>
                ))}
              </div>
            )}

            {discoverError && (
              <div className="p-2 rounded bg-red-950/30 border border-red-500/40 text-[11px] text-red-300">
                {discoverError}
              </div>
            )}

            {discoveredPaths.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-[10px] text-gray-400">
                  Click any discovered path to fill Response JSON Path ({discoveredPaths.length} fields found):
                </p>
                <div className="flex flex-wrap gap-1.5 max-h-36 overflow-y-auto p-1">
                  {discoveredPaths.map((dp) => {
                    const isNumeric = dp.value_type === "number" || dp.value_type === "integer";
                    const isSelected = sourcePath === dp.path;
                    return (
                      <button
                        key={dp.path}
                        type="button"
                        onClick={() => setSourcePath(dp.path)}
                        className={`px-2 py-1 rounded-md text-[10px] border transition-colors text-left ${
                          isSelected
                            ? "bg-brand-500/30 border-brand-400 text-white"
                            : isNumeric
                            ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300 hover:border-emerald-400"
                            : "bg-surface-base border-surface-border text-gray-300 hover:border-gray-500"
                        }`}
                      >
                        <span className="font-bold">{dp.path}</span>
                        <span className="text-gray-400 ml-1">
                          = {String(dp.sample_value).slice(0, 24)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          {/* Add New Rule Form */}
          <form onSubmit={handleCreateRule} className="p-4 rounded-xl bg-surface-card/40 border border-surface-border space-y-3">
            <h4 className="text-[11px] font-bold text-white uppercase tracking-wider flex items-center space-x-1.5">
              <Plus className="w-3.5 h-3.5 text-brand-400" />
              <span>Add Dynamic JSON-Path Rule</span>
            </h4>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <label className="block text-[10px] text-gray-400 uppercase mb-1">
                  Response JSON Path
                </label>
                <input
                  type="text"
                  value={sourcePath}
                  onChange={(e) => setSourcePath(e.target.value)}
                  placeholder="e.g. current_weather.temperature or items[0].price"
                  className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[10px] text-gray-400 uppercase mb-1">Operator</label>
                  <select
                    value={operator}
                    onChange={(e) => setOperator(e.target.value)}
                    className="w-full px-2.5 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                  >
                    <option value=">">&gt;</option>
                    <option value=">=">&gt;=</option>
                    <option value="<">&lt;</option>
                    <option value="<=">&lt;=</option>
                    <option value="==">==</option>
                    <option value="!=">!=</option>
                    <option value="between">between</option>
                    <option value="outside">outside</option>
                  </select>
                </div>

                <div>
                  <label className="block text-[10px] text-gray-400 uppercase mb-1">Severity</label>
                  <select
                    value={severity}
                    onChange={(e) => setSeverity(e.target.value as "INFO" | "WARNING" | "CRITICAL")}
                    className="w-full px-2.5 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                  >
                    <option value="INFO">INFO</option>
                    <option value="WARNING">WARNING</option>
                    <option value="CRITICAL">CRITICAL</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-[10px] text-gray-400 uppercase mb-1">
                  {operator === "between" || operator === "outside" ? "Threshold Min" : "Threshold Value"}
                </label>
                <input
                  type="text"
                  value={thresholdText}
                  onChange={(e) => setThresholdText(e.target.value)}
                  placeholder="e.g. 4000 or 45.5"
                  className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                  required
                />
              </div>

              {(operator === "between" || operator === "outside") ? (
                <div>
                  <label className="block text-[10px] text-gray-400 uppercase mb-1">
                    Threshold Max
                  </label>
                  <input
                    type="text"
                    value={thresholdMaxText}
                    onChange={(e) => setThresholdMaxText(e.target.value)}
                    placeholder="e.g. 5000"
                    className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                    required
                  />
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[10px] text-gray-400 uppercase mb-1">
                      Source Unit (Optional)
                    </label>
                    <input
                      type="text"
                      value={sourceUnit}
                      onChange={(e) => setSourceUnit(e.target.value)}
                      placeholder="e.g. bar, F"
                      className="w-full px-2.5 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[10px] text-gray-400 uppercase mb-1">
                      Target Unit (Optional)
                    </label>
                    <input
                      type="text"
                      value={targetUnit}
                      onChange={(e) => setTargetUnit(e.target.value)}
                      placeholder="e.g. psi, C"
                      className="w-full px-2.5 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                    />
                  </div>
                </div>
              )}

              <div>
                <label className="block text-[10px] text-gray-400 uppercase mb-1">
                  When Filter Path (Optional)
                </label>
                <input
                  type="text"
                  value={whenPath}
                  onChange={(e) => setWhenPath(e.target.value)}
                  placeholder="e.g. symbol, ticker, well_id"
                  className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                />
              </div>

              <div>
                <label className="block text-[10px] text-gray-400 uppercase mb-1">
                  When Equals Value (Optional)
                </label>
                <input
                  type="text"
                  value={whenEquals}
                  onChange={(e) => setWhenEquals(e.target.value)}
                  placeholder="e.g. BTCUSDT or ETHUSDT"
                  className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                />
              </div>

              <div className="sm:col-span-2 p-3 rounded-lg bg-surface-base/70 border border-surface-border space-y-2">
                <label className="flex items-center space-x-2 cursor-pointer text-xs text-gray-200">
                  <input
                    type="checkbox"
                    checked={enableTimer}
                    onChange={(e) => setEnableTimer(e.target.checked)}
                    className="rounded border-surface-border"
                  />
                  <span className="font-bold text-emerald-300">
                    Enable Background Timer Monitoring (Auto-Poll)
                  </span>
                </label>

                {enableTimer && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <span className="text-[10px] text-gray-400 uppercase">Interval (sec, min 10):</span>
                    <input
                      type="number"
                      min={10}
                      value={timerSeconds}
                      onChange={(e) => setTimerSeconds(e.target.value)}
                      className="w-24 px-2.5 py-1 rounded bg-surface-base border border-surface-border text-white text-xs"
                    />
                    {[30, 60, 300, 900].map((sec) => (
                      <button
                        key={sec}
                        type="button"
                        onClick={() => setTimerSeconds(String(sec))}
                        className="px-2 py-1 rounded text-[10px] bg-surface-card border border-surface-border text-gray-300 hover:text-white"
                      >
                        {sec < 60 ? `${sec}s` : `${sec / 60}m`}
                      </button>
                    ))}
                    <span className="text-[10px] text-gray-500">
                      Uses probe parameters above ({Object.keys(probeParamValues).length > 0 ? JSON.stringify(probeParamValues) : "none"})
                    </span>
                  </div>
                )}
              </div>

              <div className="sm:col-span-2">
                <label className="block text-[10px] text-gray-400 uppercase mb-1">
                  Alert Message
                </label>
                <input
                  type="text"
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                  placeholder="Message displayed when this rule triggers"
                  className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                  required
                />
              </div>
            </div>

            {/* Dry-run Sample Tester */}
            <div className="pt-2 border-t border-surface-border/60 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] text-gray-400 uppercase font-bold">
                  Dry-Run Sample JSON Payload (Test Path Before Saving)
                </span>
                <button
                  type="button"
                  onClick={handleTestDryRun}
                  disabled={isTesting}
                  className="tactile-btn px-3 py-1 rounded-md text-[11px] text-cyan-300 border border-cyan-500/40 bg-cyan-500/10 flex items-center space-x-1.5"
                >
                  {isTesting ? <Loader2 className="w-3 h-3 animate-spin" /> : <Play className="w-3 h-3" />}
                  <span>Test Rule</span>
                </button>
              </div>
              <textarea
                rows={3}
                value={sampleJsonText}
                onChange={(e) => setSampleJsonText(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-[11px] text-gray-300 font-mono"
              />
              {testResult && (
                <div
                  className={`p-2.5 rounded-lg border text-[11px] ${
                    testResult.error
                      ? "bg-red-950/30 border-red-500/40 text-red-300"
                      : testResult.triggered
                      ? "bg-amber-950/30 border-amber-500/40 text-amber-300"
                      : "bg-emerald-950/30 border-emerald-500/40 text-emerald-300"
                  }`}
                >
                  {testResult.error ? (
                    <span>Error: {testResult.error}</span>
                  ) : (
                    <span>
                      Extracted: <strong>{JSON.stringify(testResult.extracted_raw_value)}</strong> · Evaluated:{" "}
                      <strong>
                        {JSON.stringify(testResult.evaluated_value)}
                        {testResult.unit ? ` ${testResult.unit}` : ""}
                      </strong>{" "}
                      · Status:{" "}
                      <strong>{testResult.triggered ? `TRIGGERED (${testResult.severity})` : "SAFE (Not Triggered)"}</strong>
                    </span>
                  )}
                </div>
              )}
            </div>

            <div className="pt-2 flex items-center justify-end space-x-3">
              <button
                type="button"
                onClick={onClose}
                className="tactile-btn px-4 py-2 rounded-lg text-xs text-gray-300 border border-surface-border"
              >
                Close
              </button>
              <button
                type="submit"
                disabled={isSaving}
                className="tactile-btn px-4 py-2 rounded-lg text-xs font-bold text-white bg-brand-600/80 border border-brand-500 flex items-center space-x-1.5"
              >
                {isSaving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <CheckCircle2 className="w-3.5 h-3.5" />}
                <span>Save Rule</span>
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
};
