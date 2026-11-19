import React, { useState, useEffect } from "react";
import { X, Plus, AlertCircle, Loader2, Sparkles, Server } from "lucide-react";
import { CreateEndpointPayload, APISourceItem } from "../../types/workspace";

interface AddEndpointModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (payload: CreateEndpointPayload) => Promise<void>;
  workspaceName: string;
  targetSource?: APISourceItem | null;
  sources?: APISourceItem[];
}

export const AddEndpointModal: React.FC<AddEndpointModalProps> = ({
  isOpen,
  onClose,
  onSubmit,
  workspaceName,
  targetSource,
  sources = [],
}) => {
  const [selectedSourceId, setSelectedSourceId] = useState<string>(targetSource?.id || "");
  const [operationKey, setOperationKey] = useState("");
  const [name, setName] = useState("");
  const [httpMethod, setHttpMethod] = useState("GET");
  const [path, setPath] = useState("/v1/resource");
  const [description, setDescription] = useState("");
  const [paramName, setParamName] = useState("");
  const [paramType, setParamType] = useState<"string" | "number">("string");
  const [paramRequired, setParamRequired] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (targetSource) {
      setSelectedSourceId(targetSource.id);
    } else if (sources.length > 0 && !selectedSourceId) {
      setSelectedSourceId(sources[0].id);
    }
  }, [targetSource, sources, selectedSourceId]);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!operationKey.trim() || !name.trim() || !path.trim()) {
      setError("Operation Key, Name, and Path are required.");
      return;
    }

    setIsSubmitting(true);
    setError(null);
    try {
      const payload: CreateEndpointPayload = {
        operation_key: operationKey.trim(),
        name: name.trim(),
        http_method: httpMethod,
        path: path.trim(),
        description: description.trim() || undefined,
        source_id: selectedSourceId || undefined,
        parameters: paramName.trim()
          ? [
              {
                name: paramName.trim(),
                location: "query",
                data_type: paramType,
                is_required: paramRequired,
              },
            ]
          : [],
      };

      await onSubmit(payload);
      onClose();
      // Reset form
      setOperationKey("");
      setName("");
      setHttpMethod("GET");
      setPath("/v1/resource");
      setDescription("");
      setParamName("");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to register endpoint");
    } finally {
      setIsSubmitting(false);
    }
  };

  const loadTemplate = (type: "stockprice" | "inflation" | "sensor") => {
    if (type === "stockprice") {
      setOperationKey("get_stock_quote");
      setName("Real-time Stock Price Quote");
      setHttpMethod("GET");
      setPath("/v1/stockprice");
      setDescription("Fetch real-time stock share prices and trading volumes by ticker symbol.");
      setParamName("ticker");
      setParamType("string");
      setParamRequired(true);
    } else if (type === "inflation") {
      setOperationKey("get_country_inflation");
      setName("National Inflation Rate Data");
      setHttpMethod("GET");
      setPath("/v1/inflation");
      setDescription("Retrieve historical and annual inflation metrics by country name.");
      setParamName("country");
      setParamType("string");
      setParamRequired(true);
    } else {
      setOperationKey("query_downhole_sensor");
      setName("Downhole Sensor Telemetry Stream");
      setHttpMethod("GET");
      setPath("/v1/telemetry/downhole");
      setDescription(
        "Retrieve live hydraulic pressure, drill rotational speed, and temperature telemetry from wellbore downhole sensor string."
      );
      setParamName("sensor_id");
      setParamType("string");
      setParamRequired(true);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm">
      <div className="tactile-convex w-full max-w-lg rounded-2xl border border-surface-border p-6 shadow-2xl flex flex-col space-y-4 animate-in fade-in duration-200">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-surface-border pb-3">
          <div className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-lg tactile-concave flex items-center justify-center text-brand-400 border border-brand-500/20">
              <Plus className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-xs font-bold text-white font-mono uppercase tracking-wider">
                Mount Dynamic Tool Endpoint
              </h3>
              <p className="text-[11px] font-mono text-gray-400">
                Workspace: <span className="text-brand-300 font-semibold">{workspaceName}</span>
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            className="p-1.5 rounded-lg tactile-btn text-gray-400 hover:text-white cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Quick Presets */}
        <div className="flex items-center space-x-2 bg-surface-base/80 p-2.5 rounded-xl border border-surface-border">
          <Sparkles className="w-3.5 h-3.5 text-brand-400 shrink-0 ml-1" />
          <span className="text-[10px] font-mono text-gray-400 shrink-0">Quick Presets:</span>
          <div className="flex items-center space-x-1.5 overflow-x-auto">
            <button
              type="button"
              onClick={() => loadTemplate("stockprice")}
              className="text-[10px] font-mono px-2 py-0.5 rounded bg-surface-subtle hover:bg-surface-border text-gray-300 border border-surface-border cursor-pointer transition-colors"
            >
              Stock Price (/v1/stockprice)
            </button>
            <button
              type="button"
              onClick={() => loadTemplate("inflation")}
              className="text-[10px] font-mono px-2 py-0.5 rounded bg-surface-subtle hover:bg-surface-border text-gray-300 border border-surface-border cursor-pointer transition-colors"
            >
              Inflation (/v1/inflation)
            </button>
            <button
              type="button"
              onClick={() => loadTemplate("sensor")}
              className="text-[10px] font-mono px-2 py-0.5 rounded bg-surface-subtle hover:bg-surface-border text-gray-300 border border-surface-border cursor-pointer transition-colors"
            >
              Rig Telemetry
            </button>
          </div>
        </div>

        {/* Error Alert */}
        {error && (
          <div className="flex items-center space-x-2 p-2.5 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-mono">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="flex flex-col space-y-3.5">
          {/* Target API Source Selector */}
          {sources.length > 0 && (
            <div className="flex flex-col space-y-1">
              <label className="text-[10px] font-mono uppercase text-gray-400 font-bold flex items-center space-x-1">
                <Server className="w-3 h-3 text-brand-400" />
                <span>Target API Source</span>
              </label>
              <select
                value={selectedSourceId}
                onChange={(e) => setSelectedSourceId(e.target.value)}
                className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-brand-300 border border-surface-border bg-surface-base outline-none cursor-pointer"
              >
                {sources.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.base_url})
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Operation Key & Method */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2 flex flex-col space-y-1">
              <label className="text-[10px] font-mono uppercase text-gray-400 font-bold">
                Operation Key (Tool ID) *
              </label>
              <input
                type="text"
                value={operationKey}
                onChange={(e) => setOperationKey(e.target.value)}
                placeholder="e.g. get_stock_price"
                className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
                required
              />
            </div>

            <div className="flex flex-col space-y-1">
              <label className="text-[10px] font-mono uppercase text-gray-400 font-bold">
                Method
              </label>
              <select
                value={httpMethod}
                onChange={(e) => setHttpMethod(e.target.value)}
                className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono font-bold text-white border border-surface-border bg-surface-base outline-none cursor-pointer"
              >
                <option value="GET">GET</option>
                <option value="POST">POST</option>
                <option value="PUT">PUT</option>
                <option value="DELETE">DELETE</option>
              </select>
            </div>
          </div>

          {/* Name and Path */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="flex flex-col space-y-1">
              <label className="text-[10px] font-mono uppercase text-gray-400 font-bold">
                Endpoint Name *
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Stock Price Quote"
                className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
                required
              />
            </div>

            <div className="flex flex-col space-y-1">
              <label className="text-[10px] font-mono uppercase text-gray-400 font-bold">
                Path (Include /v1/ if needed) *
              </label>
              <input
                type="text"
                value={path}
                onChange={(e) => setPath(e.target.value)}
                placeholder="/v1/stockprice"
                className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
                required
              />
            </div>
          </div>

          {/* Primary Parameter */}
          <div className="tactile-concave p-3 rounded-xl border border-surface-border flex flex-col space-y-1.5">
            <span className="text-[10px] font-mono uppercase text-gray-400 font-bold">
              Primary Query Parameter (e.g. ticker, q, symbol)
            </span>
            <div className="grid grid-cols-3 gap-2">
              <input
                type="text"
                value={paramName}
                onChange={(e) => setParamName(e.target.value)}
                placeholder="Parameter key (e.g. ticker)"
                className="tactile-convex rounded-lg px-2.5 py-1.5 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none"
              />
              <select
                value={paramType}
                onChange={(e) => setParamType(e.target.value as "string" | "number")}
                className="tactile-convex rounded-lg px-2.5 py-1.5 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none cursor-pointer"
              >
                <option value="string">string</option>
                <option value="number">number</option>
              </select>
              <label className="flex items-center space-x-2 text-xs font-mono text-gray-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={paramRequired}
                  onChange={(e) => setParamRequired(e.target.checked)}
                  className="rounded accent-brand-500 cursor-pointer"
                />
                <span>Required</span>
              </label>
            </div>
          </div>

          {/* Description */}
          <div className="flex flex-col space-y-1">
            <label className="text-[10px] font-mono uppercase text-gray-400 font-bold">
              Tool Description for AI Reasoning
            </label>
            <textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={2}
              placeholder="Explain what data this endpoint returns so the LLM knows when to call it..."
              className="tactile-concave rounded-xl px-3 py-2 text-xs font-sans text-white border border-surface-border focus:border-brand-500 outline-none resize-none"
            />
          </div>

          {/* Footer Actions */}
          <div className="flex items-center justify-end space-x-2.5 pt-2 border-t border-surface-border">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-1.5 rounded-xl tactile-btn text-xs font-mono text-gray-400 hover:text-white cursor-pointer"
            >
              Cancel
            </button>

            <button
              type="submit"
              disabled={isSubmitting}
              className="px-4 py-1.5 rounded-xl tactile-btn bg-brand-500/20 text-brand-300 hover:text-brand-200 border border-brand-500/40 text-xs font-mono font-bold tracking-wider uppercase cursor-pointer flex items-center space-x-1.5 disabled:opacity-50"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Mounting...</span>
                </>
              ) : (
                <>
                  <Plus className="w-3.5 h-3.5" />
                  <span>Mount Endpoint</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
