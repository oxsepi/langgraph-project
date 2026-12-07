import React, { useState, useMemo } from "react";
import {
  Server,
  Key,
  ShieldCheck,
  Globe,
  Lock,
  Plus,
  Trash2,
  Pencil,
  AlertTriangle,
  Loader2,
  ChevronDown,
  ChevronUp,
  Search,
} from "lucide-react";
import { APISourceItem, EndpointItem } from "../../types/workspace";

interface APISourceCardProps {
  source: APISourceItem;
  endpoints: EndpointItem[];
  onAddEndpointClick?: (source: APISourceItem) => void;
  onDeleteClick?: (source: APISourceItem) => Promise<void>;
  onEditEndpoint?: (endpoint: EndpointItem) => void;
  onManageEndpointRules?: (endpoint: EndpointItem) => void;
  onDeleteEndpoint?: (endpoint: EndpointItem) => void;
  onToggleEndpoint?: (endpoint: EndpointItem, enabled: boolean) => Promise<void>;
}

export const APISourceCard: React.FC<APISourceCardProps> = ({
  source,
  endpoints,
  onAddEndpointClick,
  onDeleteClick,
  onEditEndpoint,
  onManageEndpointRules,
  onDeleteEndpoint,
  onToggleEndpoint,
}) => {
  const [isConfirmingDelete, setIsConfirmingDelete] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [isExpanded, setIsExpanded] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [togglingId, setTogglingId] = useState<string | null>(null);
  const [confirmDeleteEpId, setConfirmDeleteEpId] = useState<string | null>(null);
  const [deletingEpId, setDeletingEpId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Filter only endpoints belonging to this source
  const sourceEndpoints = useMemo(() => {
    return endpoints.filter((ep) => ep.api_source_id === source.id);
  }, [endpoints, source.id]);

  const filteredEndpoints = useMemo(() => {
    if (!searchQuery.trim()) return sourceEndpoints;
    const q = searchQuery.toLowerCase();
    return sourceEndpoints.filter(
      (ep) =>
        ep.name.toLowerCase().includes(q) ||
        ep.operation_key.toLowerCase().includes(q) ||
        ep.path.toLowerCase().includes(q)
    );
  }, [sourceEndpoints, searchQuery]);

  const activeCount = sourceEndpoints.filter((e) => e.is_enabled).length;

  const handleDelete = async () => {
    if (!onDeleteClick) return;
    setIsDeleting(true);
    setActionError(null);
    try {
      await onDeleteClick(source);
      setIsConfirmingDelete(false);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "Failed to delete API source");
    } finally {
      setIsDeleting(false);
    }
  };

  const handleToggle = async (ep: EndpointItem) => {
    if (!onToggleEndpoint) return;
    setTogglingId(ep.id);
    setActionError(null);
    try {
      await onToggleEndpoint(ep, !ep.is_enabled);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "Failed to toggle endpoint status");
    } finally {
      setTogglingId(null);
    }
  };

  const handleConfirmDeleteEndpoint = async (ep: EndpointItem) => {
    if (!onDeleteEndpoint) return;
    setDeletingEpId(ep.id);
    setActionError(null);
    try {
      await onDeleteEndpoint(ep);
      setConfirmDeleteEpId(null);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "Failed to delete endpoint");
    } finally {
      setDeletingEpId(null);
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

      {actionError && (
        <div className="p-2 rounded-lg bg-red-500/10 border border-red-500/30 flex items-center justify-between text-xs font-mono text-red-400">
          <div className="flex items-center space-x-1.5">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span>{actionError}</span>
          </div>
          <button
            type="button"
            onClick={() => setActionError(null)}
            className="text-[10px] text-gray-400 hover:text-white"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Description */}
      {source.description && (
        <p className="text-xs text-gray-300 leading-relaxed font-sans border-l-2 border-brand-500/30 pl-2.5">
          {source.description}
        </p>
      )}

      {/* Endpoints Collapsible Header & Action Bar */}
      <div className="pt-2 border-t border-surface-border/60">
        <div className="flex items-center justify-between mb-3">
          <button
            type="button"
            onClick={() => setIsExpanded(!isExpanded)}
            className="flex items-center space-x-2 text-xs font-mono text-gray-300 hover:text-white cursor-pointer group"
          >
            {isExpanded ? (
              <ChevronUp className="w-4 h-4 text-brand-400 transition-transform" />
            ) : (
              <ChevronDown className="w-4 h-4 text-brand-400 transition-transform" />
            )}
            <span className="font-bold tracking-wide">Mounted Tool Endpoints</span>
            <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-surface-subtle border border-surface-border text-brand-300">
              {activeCount} / {sourceEndpoints.length} Active
            </span>
          </button>

          <div className="flex items-center space-x-2">
            {sourceEndpoints.length > 2 && isExpanded && (
              <div className="relative">
                <Search className="w-3 h-3 text-gray-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter endpoints..."
                  className="pl-7 pr-2.5 py-1 text-[10px] font-mono bg-surface-base text-gray-300 rounded-lg border border-surface-border focus:border-brand-500 outline-none w-36"
                />
              </div>
            )}

            <div className="text-[10px] font-mono text-gray-500 hidden sm:flex items-center space-x-1">
              <ShieldCheck className="w-3 h-3 text-emerald-500" />
              <span>Guard Active</span>
            </div>

            {onAddEndpointClick && (
              <button
                type="button"
                onClick={() => onAddEndpointClick(source)}
                className="text-[10px] font-mono px-2.5 py-1 rounded bg-brand-500/10 hover:bg-brand-500/20 text-brand-300 border border-brand-500/30 flex items-center space-x-1 cursor-pointer transition-colors"
              >
                <Plus className="w-3 h-3" />
                <span>Add Endpoint</span>
              </button>
            )}
          </div>
        </div>

        {/* Collapsible Content */}
        {isExpanded && (
          <div>

            {filteredEndpoints.length > 0 ? (
              <div className="flex flex-col space-y-2 mt-2 max-h-[380px] overflow-y-auto pr-1 scrollbar-thin">
                {filteredEndpoints.map((ep) => {
                  const isEnabled = ep.is_enabled;
                  const isToggling = togglingId === ep.id;
                  const isConfirmingEpDelete = confirmDeleteEpId === ep.id;
                  const isDeletingThis = deletingEpId === ep.id;

                  return (
                    <div
                      key={ep.id}
                      className={`tactile-concave rounded-xl p-3 border transition-all flex items-center justify-between ${
                        isEnabled
                          ? "border-surface-border bg-surface-base/80"
                          : "border-surface-border/40 bg-surface-base/30 opacity-60"
                      }`}
                    >
                      {/* Left: Status Toggle & Info */}
                      <div className="flex items-center space-x-3 min-w-0">
                        {/* Interactive Toggle Switch */}
                        <button
                          type="button"
                          onClick={() => handleToggle(ep)}
                          disabled={isToggling}
                          title={isEnabled ? "Click to disable tool for agent" : "Click to enable tool for agent"}
                          className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out outline-none ${
                            isEnabled ? "bg-emerald-600" : "bg-gray-700"
                          }`}
                        >
                          <span
                            className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out ${
                              isEnabled ? "translate-x-4" : "translate-x-0"
                            }`}
                          />
                        </button>

                        {/* HTTP Method Badge */}
                        <span
                          className={`text-[9px] font-mono font-bold px-1.5 py-0.5 rounded uppercase shrink-0 ${
                            ep.http_method === "GET"
                              ? "bg-emerald-500/20 text-emerald-400 border border-emerald-500/30"
                              : ep.http_method === "POST"
                              ? "bg-blue-500/20 text-blue-400 border border-blue-500/30"
                              : "bg-amber-500/20 text-amber-400 border border-amber-500/30"
                          }`}
                        >
                          {ep.http_method}
                        </span>

                        {/* Title, Tool Key, and Path */}
                        <div className="truncate min-w-0">
                          <div className="flex items-center space-x-2">
                            <span className="text-xs font-mono font-bold text-white truncate">
                              {ep.name}
                            </span>
                            <span className="text-[10px] font-mono text-brand-300 bg-surface-subtle px-1.5 py-0.2 rounded border border-surface-border shrink-0">
                              {ep.operation_key}
                            </span>
                          </div>
                          <p className="text-[10px] font-mono text-gray-500 truncate mt-0.5">
                            {ep.path}
                          </p>
                        </div>
                      </div>

                      {/* Right: Actions */}
                      <div className="flex items-center space-x-1.5 shrink-0 ml-3">
                        {isConfirmingEpDelete ? (
                          <div className="flex items-center space-x-1.5 bg-red-500/10 border border-red-500/30 rounded-lg px-2 py-1">
                            <span className="text-[10px] font-mono text-red-400">Delete?</span>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteEpId(null)}
                              className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-surface-base text-gray-400 hover:text-white border border-surface-border"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={() => handleConfirmDeleteEndpoint(ep)}
                              disabled={isDeletingThis}
                              className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-red-500/30 text-red-300 hover:bg-red-500/40 border border-red-500/50 flex items-center space-x-1"
                            >
                              {isDeletingThis ? <Loader2 className="w-2.5 h-2.5 animate-spin" /> : null}
                              <span>Confirm</span>
                            </button>
                          </div>
                        ) : (
                          <>
                            {isEnabled ? (
                              <span className="text-[9px] font-mono text-emerald-400 hidden sm:inline-block mr-1">
                                ACTIVE
                              </span>
                            ) : (
                              <span className="text-[9px] font-mono text-gray-500 hidden sm:inline-block mr-1">
                                DISABLED
                              </span>
                            )}

                            {onManageEndpointRules && (
                              <button
                                type="button"
                                onClick={() => onManageEndpointRules(ep)}
                                className="p-1.5 rounded hover:bg-amber-500/10 text-gray-400 hover:text-amber-300 transition-colors cursor-pointer"
                                title="Configure Dynamic Rules"
                              >
                                <ShieldCheck className="w-3.5 h-3.5" />
                              </button>
                            )}

                            {onEditEndpoint && (
                              <button
                                type="button"
                                onClick={() => onEditEndpoint(ep)}
                                className="p-1.5 rounded hover:bg-surface-subtle text-gray-400 hover:text-amber-400 transition-colors cursor-pointer"
                                title="Edit Endpoint"
                              >
                                <Pencil className="w-3.5 h-3.5" />
                              </button>
                            )}

                            {onDeleteEndpoint && (
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteEpId(ep.id)}
                                className="p-1.5 rounded hover:bg-red-500/10 text-gray-500 hover:text-red-400 transition-colors cursor-pointer"
                                title="Delete Endpoint"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="text-[11px] font-mono text-gray-500 italic py-2">
                {searchQuery
                  ? "No endpoints match your filter query."
                  : "No endpoints mounted for this source yet."}
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
