import React, { useState, useEffect } from "react";
import { X, Pencil, AlertCircle, Loader2 } from "lucide-react";
import { EndpointItem, UpdateEndpointPayload } from "../../types/workspace";

interface EditEndpointModalProps {
  isOpen: boolean;
  onClose: () => void;
  endpoint: EndpointItem | null;
  workspaceName: string;
  onSubmit: (endpointId: string, payload: UpdateEndpointPayload) => Promise<void>;
}

export const EditEndpointModal: React.FC<EditEndpointModalProps> = ({
  isOpen,
  onClose,
  endpoint,
  workspaceName,
  onSubmit,
}) => {
  const [operationKey, setOperationKey] = useState("");
  const [name, setName] = useState("");
  const [httpMethod, setHttpMethod] = useState("GET");
  const [path, setPath] = useState("/");
  const [description, setDescription] = useState("");
  const [paramName, setParamName] = useState("");
  const [paramType, setParamType] = useState<"string" | "number">("string");
  const [paramRequired, setParamRequired] = useState(true);
  const [maxRetries, setMaxRetries] = useState("0");
  const [backoffSeconds, setBackoffSeconds] = useState("0.5");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (endpoint) {
      setOperationKey(endpoint.operation_key || "");
      setName(endpoint.name || "");
      setHttpMethod(endpoint.http_method || "GET");
      setPath(endpoint.path || "/");
      setDescription(endpoint.description || "");
      setMaxRetries(String(endpoint.retry_config?.max_retries ?? 0));
      setBackoffSeconds(String(endpoint.retry_config?.backoff_seconds ?? 0.5));
      setError(null);
    }
  }, [endpoint]);

  if (!isOpen || !endpoint) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!operationKey.trim() || !name.trim() || !path.trim()) {
      setError("Operation Key, Name, and Path are required.");
      return;
    }

    setIsSubmitting(true);
    setError(null);
    try {
      const payload: UpdateEndpointPayload = {
        operation_key: operationKey.trim(),
        name: name.trim(),
        http_method: httpMethod,
        path: path.trim(),
        description: description.trim() || undefined,
        parameters: paramName.trim()
          ? [
              {
                name: paramName.trim(),
                location: "query",
                data_type: paramType,
                is_required: paramRequired,
              },
            ]
          : undefined,
        retry_config: {
          max_retries: Math.max(0, Math.min(5, parseInt(maxRetries, 10) || 0)),
          backoff_seconds: Math.max(0, Math.min(10, parseFloat(backoffSeconds) || 0.5)),
        },
      };

      await onSubmit(endpoint.id, payload);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update endpoint");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm">
      <div className="tactile-convex w-full max-w-lg rounded-2xl border border-surface-border p-6 shadow-2xl flex flex-col space-y-4 animate-in fade-in duration-200">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-surface-border pb-3">
          <div className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-lg tactile-concave flex items-center justify-center text-amber-400 border border-amber-500/20">
              <Pencil className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-xs font-bold text-white font-mono uppercase tracking-wider">
                Edit Dynamic Tool Endpoint
              </h3>
              <p className="text-[11px] font-mono text-gray-400">
                Workspace: <span className="text-brand-300 font-semibold">{workspaceName}</span>
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg tactile-btn text-gray-400 hover:text-white cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Error Alert */}
        {error && (
          <div className="flex items-center space-x-2 p-2.5 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-mono">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="flex flex-col space-y-3.5">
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
                HTTP Method
              </label>
              <select
                value={httpMethod}
                onChange={(e) => setHttpMethod(e.target.value)}
                className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none cursor-pointer"
              >
                <option value="GET">GET</option>
                <option value="POST">POST</option>
                <option value="PUT">PUT</option>
                <option value="DELETE">DELETE</option>
              </select>
            </div>
          </div>

          {/* Endpoint Name */}
          <div className="flex flex-col space-y-1">
            <label className="text-[10px] font-mono uppercase text-gray-400 font-bold">
              Endpoint Name *
            </label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Live Stock Quote"
              className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
              required
            />
          </div>

          {/* Path */}
          <div className="flex flex-col space-y-1">
            <label className="text-[10px] font-mono uppercase text-gray-400 font-bold">
              Target Path *
            </label>
            <input
              type="text"
              value={path}
              onChange={(e) => setPath(e.target.value)}
              placeholder="e.g. /v1/stockprice"
              className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-brand-300 border border-surface-border focus:border-brand-500 outline-none"
              required
            />
          </div>

          {/* Description */}
          <div className="flex flex-col space-y-1">
            <label className="text-[10px] font-mono uppercase text-gray-400 font-bold">
              Description (Used by Agent LLM)
            </label>
            <textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={2}
              placeholder="Describe tool purpose and output format..."
              className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none resize-none"
            />
          </div>

          {/* Primary Parameter (Optional / Query) */}
          <div className="p-3 rounded-xl border border-surface-border/80 bg-surface-base/50 flex flex-col space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-mono font-bold uppercase text-gray-400">
                Primary Query Parameter (Optional)
              </span>
              <span className="text-[9px] font-mono text-gray-500">Query String</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <div className="sm:col-span-2">
                <input
                  type="text"
                  value={paramName}
                  onChange={(e) => setParamName(e.target.value)}
                  placeholder="Param name (e.g. ticker)"
                  className="w-full tactile-concave rounded-lg px-2.5 py-1.5 text-xs font-mono text-white border border-surface-border outline-none"
                />
              </div>
              <div className="flex items-center space-x-1.5">
                <select
                  value={paramType}
                  onChange={(e) => setParamType(e.target.value as "string" | "number")}
                  className="tactile-concave rounded-lg px-2 py-1.5 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none flex-1"
                >
                  <option value="string">string</option>
                  <option value="number">number</option>
                </select>
                <button
                  type="button"
                  onClick={() => setParamRequired(!paramRequired)}
                  className={`px-2 py-1.5 rounded text-[10px] font-mono font-bold border transition-colors ${
                    paramRequired
                      ? "bg-amber-500/10 text-amber-400 border-amber-500/30"
                      : "bg-surface-subtle text-gray-500 border-surface-border"
                  }`}
                  title={paramRequired ? "Required parameter" : "Optional parameter"}
                >
                  {paramRequired ? "REQ" : "OPT"}
                </button>
              </div>
            </div>
          </div>

          {/* Retry Policy */}
          <div className="p-3 rounded-xl bg-surface-base/50 border border-surface-border/60 flex flex-col space-y-2">
            <label className="text-[10px] font-mono uppercase text-gray-400 font-bold">
              Retry Policy (Transient Network / 5xx / 429)
            </label>
            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col space-y-1">
                <label className="text-[10px] font-mono text-gray-400">Max Retries (0 - 5)</label>
                <input
                  type="number"
                  min={0}
                  max={5}
                  value={maxRetries}
                  onChange={(e) => setMaxRetries(e.target.value)}
                  className="tactile-concave rounded-lg px-2.5 py-1.5 text-xs font-mono text-white border border-surface-border outline-none"
                />
              </div>
              <div className="flex flex-col space-y-1">
                <label className="text-[10px] font-mono text-gray-400">Base Backoff (sec)</label>
                <input
                  type="number"
                  min={0}
                  max={10}
                  step={0.1}
                  value={backoffSeconds}
                  onChange={(e) => setBackoffSeconds(e.target.value)}
                  className="tactile-concave rounded-lg px-2.5 py-1.5 text-xs font-mono text-white border border-surface-border outline-none"
                />
              </div>
            </div>
          </div>

          {/* Modal Actions */}
          <div className="flex items-center justify-end space-x-2 pt-3 border-t border-surface-border">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="px-4 py-2 rounded-xl tactile-btn text-xs font-mono text-gray-400 hover:text-white cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="px-4 py-2 rounded-xl text-xs font-mono font-bold text-black bg-brand-400 hover:bg-brand-300 disabled:opacity-50 flex items-center space-x-1.5 cursor-pointer shadow-lg shadow-brand-500/20"
            >
              {isSubmitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Pencil className="w-3.5 h-3.5" />}
              <span>Save Changes</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
