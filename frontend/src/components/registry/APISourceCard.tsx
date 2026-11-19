import React, { useState } from "react";
import { Server, Key, ShieldCheck, Globe, Layers, Lock, Plus, Trash2, Pencil, AlertTriangle, Loader2 } from "lucide-react";
import { APISourceItem, EndpointItem } from "../../types/workspace";

interface APISourceCardProps {
  source: APISourceItem;
  endpoints: EndpointItem[];
  onAddEndpointClick?: (source: APISourceItem) => void;
  onDeleteClick?: (source: APISourceItem) => Promise<void>;
  onEditEndpoint?: (endpoint: EndpointItem) => void;
  onDeleteEndpoint?: (endpoint: EndpointItem) => void;
}

export const APISourceCard: React.FC<APISourceCardProps> = ({
  source,
  endpoints,
  onAddEndpointClick,
  onDeleteClick,
  onEditEndpoint,
  onDeleteEndpoint,
}) => {
  const [isConfirmingDelete, setIsConfirmingDelete] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  // Filter only endpoints belonging to this source
  const sourceEndpoints = endpoints.filter((ep) => ep.api_source_id === source.id);

  const handleDelete = async () => {
    if (!onDeleteClick) return;
    setIsDeleting(true);
    try {
      await onDeleteClick(source);
    } finally {
      setIsDeleting(false);
      setIsConfirmingDelete(false);
    }
  };

  const getAuthBadge = () => {
    switch (source.auth_type) {
      case "api_key":
        return (
          <div className="flex items-center space-x-1.5 px-2.5 py-1 rounded-md bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-[10px] font-mono font-bold tracking-wider uppercase">
            <Key className="w-3 h-3 text-emerald-400" />
            <span>API Key [{source.auth_header || source.auth_param || "Header"}]</span>
          </div>
        );
      case "bearer":
        return (
          <div className="flex items-center space-x-1.5 px-2.5 py-1 rounded-md bg-blue-500/10 border border-blue-500/30 text-blue-400 text-[10px] font-mono font-bold tracking-wider uppercase">
            <Lock className="w-3 h-3 text-blue-400" />
            <span>Bearer Auth</span>
          </div>
        );
      default:
        return (
          <div className="flex items-center space-x-1.5 px-2.5 py-1 rounded-md bg-surface-border/50 border border-surface-border text-gray-400 text-[10px] font-mono font-bold tracking-wider uppercase">
            <Globe className="w-3 h-3 text-gray-400" />
            <span>Public / No Auth</span>
          </div>
        );
    }
  };

  return (
    <div className="tactile-convex rounded-xl border border-surface-border p-5 flex flex-col space-y-4 hover:border-brand-500/40 transition-colors duration-200">
      {/* Header Row */}
      <div className="flex items-start justify-between">
        <div className="flex items-center space-x-3">
          <div className="w-9 h-9 rounded-lg tactile-concave flex items-center justify-center text-brand-400 border border-brand-500/20">
            <Server className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center space-x-2">
              <h4 className="text-sm font-bold text-white font-mono tracking-wide">
                {source.name}
              </h4>
              {source.version && (
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-surface-subtle text-gray-400 font-mono border border-surface-border">
                  {source.version}
                </span>
              )}
            </div>
            <p className="text-[11px] font-mono text-gray-400 mt-0.5 flex items-center space-x-1.5">
              <span>{source.base_url}</span>
            </p>
          </div>
        </div>

        <div className="flex items-center space-x-2">
          {getAuthBadge()}
          <div className="flex items-center space-x-1 px-2 py-1 rounded-md bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 text-[10px] font-mono">
            <div className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
            <span className="uppercase">{source.status}</span>
          </div>

          {onDeleteClick && (
            <button
              type="button"
              onClick={() => setIsConfirmingDelete(true)}
              title="Delete API Source"
              className="p-1.5 rounded-md tactile-btn text-gray-400 hover:text-red-400 cursor-pointer ml-1"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Delete Confirmation Box */}
      {isConfirmingDelete && (
        <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 flex items-center justify-between">
          <div className="flex items-center space-x-2 text-xs font-mono text-red-400">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>Are you sure you want to delete this source and its tools?</span>
          </div>
          <div className="flex items-center space-x-2">
            <button
              type="button"
              onClick={() => setIsConfirmingDelete(false)}
              className="px-2.5 py-1 text-[11px] font-mono text-gray-400 hover:text-white rounded border border-surface-border"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleDelete}
              disabled={isDeleting}
              className="px-2.5 py-1 text-[11px] font-mono font-bold text-red-300 bg-red-500/20 hover:bg-red-500/30 rounded border border-red-500/40 flex items-center space-x-1"
            >
              {isDeleting ? <Loader2 className="w-3 h-3 animate-spin" /> : null}
              <span>Delete</span>
            </button>
          </div>
        </div>
      )}

      {/* Description */}
      {source.description && (
        <p className="text-xs text-gray-300 leading-relaxed font-sans border-l-2 border-brand-500/30 pl-2.5">
          {source.description}
        </p>
      )}

      {/* Endpoints Header & Action */}
      <div className="pt-2 border-t border-surface-border/60">
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center space-x-1.5 text-xs font-mono text-gray-400">
            <Layers className="w-3.5 h-3.5 text-brand-400" />
            <span className="font-semibold text-gray-300">Mounted Endpoints:</span>
            <span className="text-brand-300 font-mono">({sourceEndpoints.length})</span>
          </div>

          <div className="flex items-center space-x-2">
            <div className="text-[10px] font-mono text-gray-500 flex items-center space-x-1">
              <ShieldCheck className="w-3 h-3 text-emerald-500" />
              <span>Data Guard</span>
            </div>

            {onAddEndpointClick && (
              <button
                type="button"
                onClick={() => onAddEndpointClick(source)}
                className="text-[10px] font-mono px-2 py-0.5 rounded bg-brand-500/10 hover:bg-brand-500/20 text-brand-300 border border-brand-500/30 flex items-center space-x-1 cursor-pointer transition-colors"
              >
                <Plus className="w-3 h-3" />
                <span>Add Endpoint</span>
              </button>
            )}
          </div>
        </div>

        {sourceEndpoints.length > 0 ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mt-2">
            {sourceEndpoints.map((ep) => (
              <div
                key={ep.id}
                className="tactile-concave rounded-lg p-2.5 border border-surface-border flex items-center justify-between"
              >
                <div className="flex items-center space-x-2 truncate">
                  <span
                    className={`text-[9px] font-mono font-bold px-1.5 py-0.5 rounded uppercase shrink-0 ${
                      ep.http_method === "GET"
                        ? "bg-emerald-500/20 text-emerald-400"
                        : ep.http_method === "POST"
                        ? "bg-blue-500/20 text-blue-400"
                        : "bg-amber-500/20 text-amber-400"
                    }`}
                  >
                    {ep.http_method}
                  </span>
                  <div className="truncate">
                    <p className="text-[11px] font-mono font-bold text-gray-200 truncate">
                      {ep.name}
                    </p>
                    <p className="text-[9px] font-mono text-gray-500 truncate">
                      {ep.path}
                    </p>
                  </div>
                </div>
                <div className="flex items-center space-x-1 ml-2 shrink-0">
                  {onEditEndpoint && (
                    <button
                      type="button"
                      onClick={() => onEditEndpoint(ep)}
                      className="p-1 rounded hover:bg-surface-subtle text-gray-400 hover:text-amber-400 transition-colors"
                      title="Edit Endpoint"
                    >
                      <Pencil className="w-3 h-3" />
                    </button>
                  )}
                  {onDeleteEndpoint && (
                    <button
                      type="button"
                      onClick={() => onDeleteEndpoint(ep)}
                      className="p-1 rounded hover:bg-red-500/10 text-gray-500 hover:text-red-400 transition-colors"
                      title="Delete Endpoint"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  )}
                  <div className="w-1.5 h-1.5 rounded-full bg-brand-500/60 ml-1" />
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-[11px] font-mono text-gray-500 italic py-1">
            No endpoints mounted for this source yet.
          </p>
        )}
      </div>
    </div>
  );
};
