import React, { useState } from "react";
import { EndpointItem } from "../../types/workspace";
import { CheckCircle2, Globe, Link2, Pencil, Trash2, AlertTriangle, Loader2 } from "lucide-react";

interface EndpointCardProps {
  endpoint: EndpointItem;
  onEdit?: (endpoint: EndpointItem) => void;
  onDelete?: (endpoint: EndpointItem) => void;
}

export const EndpointCard: React.FC<EndpointCardProps> = ({
  endpoint,
  onEdit,
  onDelete,
}) => {
  const isGet = endpoint.http_method.toUpperCase() === "GET";
  const isPost = endpoint.http_method.toUpperCase() === "POST";
  const [isConfirmingDelete, setIsConfirmingDelete] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  const handleDelete = async () => {
    if (!onDelete) return;
    setIsDeleting(true);
    try {
      await onDelete(endpoint);
    } finally {
      setIsDeleting(false);
      setIsConfirmingDelete(false);
    }
  };

  return (
    <div className="tactile-convex p-5 rounded-xl border border-surface-border flex flex-col justify-between space-y-4 hover:border-surface-subtle transition-all">
      {/* Top Header */}
      <div>
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center space-x-2">
            <span
              className={`text-[10px] font-mono px-2 py-0.5 rounded font-bold uppercase tracking-wider ${
                isGet
                  ? "bg-brand-500/10 text-brand-400 border border-brand-500/30"
                  : isPost
                  ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/30"
                  : "bg-purple-500/10 text-purple-400 border border-purple-500/30"
              }`}
            >
              {endpoint.http_method}
            </span>
            <span className="text-xs font-mono font-bold text-white tracking-wide">
              {endpoint.name}
            </span>
          </div>

          <div className="flex items-center space-x-2">
            <span className="text-[10px] font-mono text-emerald-400 flex items-center space-x-1">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
              <span>Mounted</span>
            </span>

            {onEdit && (
              <button
                type="button"
                onClick={() => onEdit(endpoint)}
                className="p-1 rounded hover:bg-surface-subtle text-gray-400 hover:text-amber-400 transition-colors"
                title="Edit Endpoint"
              >
                <Pencil className="w-3.5 h-3.5" />
              </button>
            )}

            {onDelete && !isConfirmingDelete && (
              <button
                type="button"
                onClick={() => setIsConfirmingDelete(true)}
                className="p-1 rounded hover:bg-red-500/10 text-gray-500 hover:text-red-400 transition-colors"
                title="Delete Endpoint"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* Delete Confirmation Alert */}
        {isConfirmingDelete && (
          <div className="p-2.5 mb-3 rounded-lg bg-red-500/10 border border-red-500/30 flex items-center justify-between">
            <div className="flex items-center space-x-1.5 text-[11px] font-mono text-red-400">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
              <span>Delete this endpoint?</span>
            </div>
            <div className="flex items-center space-x-1.5">
              <button
                type="button"
                onClick={() => setIsConfirmingDelete(false)}
                className="px-2 py-0.5 text-[10px] font-mono text-gray-400 hover:text-white rounded border border-surface-border"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleDelete}
                disabled={isDeleting}
                className="px-2 py-0.5 text-[10px] font-mono font-bold text-red-300 bg-red-500/20 hover:bg-red-500/30 rounded border border-red-500/40 flex items-center space-x-1"
              >
                {isDeleting ? <Loader2 className="w-3 h-3 animate-spin" /> : null}
                <span>Confirm</span>
              </button>
            </div>
          </div>
        )}

        {/* Description */}
        <p className="text-xs text-gray-400 font-mono leading-relaxed mb-3">
          {endpoint.description || "Dynamic tool endpoint mounted for LangGraph agent reasoning."}
        </p>

        {/* Operation Key Pill */}
        <div className="flex items-center space-x-2 text-xs font-mono">
          <span className="text-[10px] text-gray-500 uppercase">Tool Key:</span>
          <span className="tactile-concave-sm px-2 py-0.5 rounded text-brand-300 border border-surface-border font-semibold">
            {endpoint.operation_key}
          </span>
        </div>
      </div>

      {/* Footer Path & Protocol */}
      <div className="pt-3 border-t border-surface-border/50 flex items-center justify-between text-xs font-mono text-gray-500">
        <div className="flex items-center space-x-1.5 truncate max-w-[220px]">
          <Link2 className="w-3.5 h-3.5 text-gray-600 flex-shrink-0" />
          <span className="truncate">{endpoint.path}</span>
        </div>
        <div className="flex items-center space-x-1 text-[11px] text-gray-500">
          <Globe className="w-3 h-3 text-gray-600" />
          <span>HTTP JSON</span>
        </div>
      </div>
    </div>
  );
};
