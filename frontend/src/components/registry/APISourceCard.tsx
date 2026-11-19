import React from "react";
import { Server, Key, ShieldCheck, Globe, Layers, Lock } from "lucide-react";
import { APISourceItem, EndpointItem } from "../../types/workspace";

interface APISourceCardProps {
  source: APISourceItem;
  endpoints: EndpointItem[];
  onAddEndpointClick?: (source: APISourceItem) => void;
}

export const APISourceCard: React.FC<APISourceCardProps> = ({
  source,
  endpoints,
}) => {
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
        </div>
      </div>

      {/* Description */}
      {source.description && (
        <p className="text-xs text-gray-300 leading-relaxed font-sans border-l-2 border-brand-500/30 pl-2.5">
          {source.description}
        </p>
      )}

      {/* Endpoints Count and Sub-List */}
      <div className="pt-2 border-t border-surface-border/60">
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center space-x-1.5 text-xs font-mono text-gray-400">
            <Layers className="w-3.5 h-3.5 text-brand-400" />
            <span className="font-semibold text-gray-300">Mounted Endpoints:</span>
            <span className="text-brand-300 font-mono">({endpoints.length || source.endpoints_count})</span>
          </div>
          <div className="text-[10px] font-mono text-gray-500 flex items-center space-x-1">
            <ShieldCheck className="w-3 h-3 text-emerald-500" />
            <span>Data Guard Guarded</span>
          </div>
        </div>

        {endpoints.length > 0 ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mt-2">
            {endpoints.map((ep) => (
              <div
                key={ep.id}
                className="tactile-concave rounded-lg p-2.5 border border-surface-border flex items-center justify-between"
              >
                <div className="flex items-center space-x-2 truncate">
                  <span
                    className={`text-[9px] font-mono font-bold px-1.5 py-0.5 rounded uppercase ${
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
                <div className="w-1.5 h-1.5 rounded-full bg-brand-500/60 ml-2" />
              </div>
            ))}
          </div>
        ) : (
          <p className="text-[11px] font-mono text-gray-500 italic py-1">
            No endpoints explicitly linked yet.
          </p>
        )}
      </div>
    </div>
  );
};
