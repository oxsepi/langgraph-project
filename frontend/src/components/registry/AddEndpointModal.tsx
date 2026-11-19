import React, { useState } from "react";
import { X, Plus, AlertCircle, Loader2 } from "lucide-react";
import { CreateEndpointPayload } from "../../types/workspace";

interface AddEndpointModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (payload: CreateEndpointPayload) => Promise<void>;
  workspaceName: string;
}

export const AddEndpointModal: React.FC<AddEndpointModalProps> = ({
  isOpen,
  onClose,
  onSubmit,
  workspaceName,
}) => {
  const [operationKey, setOperationKey] = useState("");
  const [name, setName] = useState("");
  const [httpMethod, setHttpMethod] = useState("GET");
  const [path, setPath] = useState("/v1/resource");
  const [description, setDescription] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
      await onSubmit({
        operation_key: operationKey.trim(),
        name: name.trim(),
        http_method: httpMethod,
        path: path.trim(),
        description: description.trim() || undefined,
      });
      onClose();
      // Reset form
      setOperationKey("");
      setName("");
      setHttpMethod("GET");
      setPath("/v1/resource");
      setDescription("");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to register endpoint");
    } finally {
      setIsSubmitting(false);
    }
  };

  const loadTemplate = (type: "nearby" | "sensor") => {
    if (type === "nearby") {
      setOperationKey("find_surrounding_cities");
      setName("Nearby Radius Cities Finder");
      setHttpMethod("GET");
      setPath("/v1/geo/nearby");
      setDescription(
        "Find cities and populated settlements within a specified kilometer radius around given latitude and longitude coordinates."
      );
    } else {
      setOperationKey("query_downhole_sensor");
      setName("Downhole Sensor Telemetry Stream");
      setHttpMethod("GET");
      setPath("/v1/telemetry/downhole");
      setDescription(
        "Retrieve live hydraulic pressure, drill rotational speed, and temperature telemetry from wellbore downhole sensor string."
      );
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm">
      <div className="tactile-convex w-full max-w-lg rounded-2xl border border-surface-border p-6 shadow-2xl flex flex-col space-y-5 animate-in fade-in duration-200">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-surface-border pb-3">
          <div className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-lg tactile-concave flex items-center justify-center text-brand-400 border border-brand-500/20">
              <Plus className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-xs font-bold text-white font-mono uppercase tracking-wider">
                Register Dynamic Tool Endpoint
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

        {/* Templates Quick Load */}
        <div className="flex items-center space-x-2 text-xs font-mono">
          <span className="text-gray-500">Quick Templates:</span>
          <button
            type="button"
            onClick={() => loadTemplate("nearby")}
            className="px-2 py-0.5 rounded tactile-btn text-[11px] text-gray-300 hover:text-brand-300 border border-surface-border"
          >
            Nearby Cities
          </button>
          <button
            type="button"
            onClick={() => loadTemplate("sensor")}
            className="px-2 py-0.5 rounded tactile-btn text-[11px] text-gray-300 hover:text-brand-300 border border-surface-border"
          >
            Sensor Telemetry
          </button>
        </div>

        {/* Error Alert */}
        {error && (
          <div className="p-3 rounded-lg bg-red-950/40 border border-red-500/40 text-red-300 text-xs font-mono flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 flex-shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Registration Form */}
        <form onSubmit={handleSubmit} className="flex flex-col space-y-4 text-xs font-mono">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-gray-400 mb-1">Operation Key (Tool Key)</label>
              <input
                type="text"
                value={operationKey}
                onChange={(e) => setOperationKey(e.target.value)}
                placeholder="e.g. get_live_radar"
                className="w-full tactile-concave rounded-lg p-2.5 text-white border border-surface-border focus:border-brand-500/60 focus:outline-none"
                required
              />
            </div>
            <div>
              <label className="block text-gray-400 mb-1">Display Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Weather Radar Stream"
                className="w-full tactile-concave rounded-lg p-2.5 text-white border border-surface-border focus:border-brand-500/60 focus:outline-none"
                required
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block text-gray-400 mb-1">HTTP Method</label>
              <select
                value={httpMethod}
                onChange={(e) => setHttpMethod(e.target.value)}
                className="w-full tactile-concave rounded-lg p-2.5 text-white border border-surface-border focus:border-brand-500/60 focus:outline-none cursor-pointer"
              >
                <option value="GET">GET</option>
                <option value="POST">POST</option>
                <option value="PUT">PUT</option>
                <option value="DELETE">DELETE</option>
              </select>
            </div>
            <div className="col-span-2">
              <label className="block text-gray-400 mb-1">Endpoint Path</label>
              <input
                type="text"
                value={path}
                onChange={(e) => setPath(e.target.value)}
                placeholder="/v1/radar"
                className="w-full tactile-concave rounded-lg p-2.5 text-white border border-surface-border focus:border-brand-500/60 focus:outline-none"
                required
              />
            </div>
          </div>

          <div>
            <label className="block text-gray-400 mb-1">
              Description & Tool Guidance for Agent
            </label>
            <textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe what data this endpoint provides and how the agent should interpret it..."
              rows={3}
              className="w-full tactile-concave rounded-lg p-2.5 text-white border border-surface-border focus:border-brand-500/60 focus:outline-none resize-none"
            />
          </div>

          {/* Form Actions */}
          <div className="pt-2 flex items-center justify-end space-x-3 border-t border-surface-border/60">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="tactile-btn px-4 py-2 rounded-lg text-gray-400 hover:text-white border border-surface-border cursor-pointer transition-all disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="tactile-btn flex items-center space-x-2 px-5 py-2 rounded-lg text-brand-300 font-bold border border-brand-500/40 hover:text-white cursor-pointer transition-all disabled:opacity-50"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin text-brand-400" />
                  <span>Registering...</span>
                </>
              ) : (
                <>
                  <Plus className="w-4 h-4 text-brand-400" />
                  <span>Register Tool</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
