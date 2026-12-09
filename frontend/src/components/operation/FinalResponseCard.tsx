import React, { Suspense, useMemo, useState } from "react";
import { Check, Copy, Sparkles } from "lucide-react";
import { parseResponseSegments } from "../../utils/chartParser";
import { CreateEndpointRulePayload, EndpointItem } from "../../types/workspace";
import { RuleProposalCard } from "./RuleProposalCard";

const LazyChartBlock = React.lazy(() =>
  import("./ChartBlock").then((m) => ({ default: m.ChartBlock }))
);

interface FinalResponseCardProps {
  response: string;
  isStreaming: boolean;
  hasAlerts: boolean;
  endpoints?: EndpointItem[];
  onApproveRuleProposal?: (endpointId: string, payload: CreateEndpointRulePayload) => Promise<void>;
}

export const FinalResponseCard: React.FC<FinalResponseCardProps> = ({
  response,
  isStreaming,
  hasAlerts,
  endpoints = [],
  onApproveRuleProposal,
}) => {
  const [copied, setCopied] = useState(false);
  const segments = useMemo(() => parseResponseSegments(response), [response]);

  if (!response && !isStreaming) {
    return null;
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(response);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard fallback
    }
  };

  return (
    <div className="tactile-convex p-5 rounded-xl border border-surface-border flex flex-col space-y-3">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-surface-border/60 pb-3">
        <div className="flex items-center space-x-2">
          <Sparkles className="w-4 h-4 text-brand-400" />
          <h3 className="text-xs font-bold text-white font-mono uppercase tracking-wider">
            Agent Synthesis & Final Response
          </h3>
          {hasAlerts && (
            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-500/10 text-amber-300 border border-amber-500/30">
              Guarded Output
            </span>
          )}
        </div>

        {response && (
          <button
            type="button"
            onClick={handleCopy}
            className="tactile-btn flex items-center space-x-1.5 px-3 py-1 rounded-md text-xs font-mono text-gray-400 hover:text-white border border-surface-border cursor-pointer transition-all"
          >
            {copied ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-400" />
                <span className="text-emerald-400">Copied</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5" />
                <span>Copy Response</span>
              </>
            )}
          </button>
        )}
      </div>

      {/* Response Body */}
      <div className="tactile-concave rounded-lg p-4 border border-surface-border">
        {response ? (
          <div className="flex flex-col space-y-2">
            {segments.map((seg, idx) =>
              seg.kind === "chart" ? (
                <Suspense
                  key={`chart-${idx}`}
                  fallback={
                    <div className="my-3 h-40 rounded-xl border border-surface-border bg-surface-base/60 flex items-center justify-center text-xs font-mono text-gray-500 animate-pulse">
                      Loading interactive chart...
                    </div>
                  }
                >
                  <LazyChartBlock spec={seg.spec} />
                </Suspense>
              ) : seg.kind === "rule_proposal" && onApproveRuleProposal ? (
                <RuleProposalCard
                  key={`rule-${idx}`}
                  proposal={seg.proposal}
                  endpoints={endpoints}
                  onApprove={onApproveRuleProposal}
                />
              ) : seg.kind === "text" ? (
                <div
                  key={`text-${idx}`}
                  className="text-xs font-mono text-gray-200 leading-relaxed whitespace-pre-wrap selection:bg-brand-500 selection:text-white"
                >
                  {seg.text}
                </div>
              ) : null
            )}
          </div>
        ) : (
          <div className="text-xs font-mono text-gray-500 italic animate-pulse">
            Synthesizing final answer from tool execution trace...
          </div>
        )}
      </div>
    </div>
  );
};
