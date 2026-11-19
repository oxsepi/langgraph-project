import React from "react";
import { EndpointItem } from "../../types/workspace";
import { CheckCircle2, Globe, Link2 } from "lucide-react";

interface EndpointCardProps {
  endpoint: EndpointItem;
}

export const EndpointCard: React.FC<EndpointCardProps> = ({ endpoint }) => {
  const isGet = endpoint.http_method.toUpperCase() === "GET";
  const isPost = endpoint.http_method.toUpperCase() === "POST";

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

          <span className="text-[10px] font-mono text-emerald-400 flex items-center space-x-1">
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
            <span>Mounted</span>
          </span>
        </div>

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
