import React from "react";
import { Play, Square, Terminal, RotateCcw, BarChart3, ShieldAlert } from "lucide-react";

interface PromptConsoleProps {
  prompt: string;
  onChangePrompt: (val: string) => void;
  onSubmit: () => void;
  onAbort: () => void;
  isStreaming: boolean;
  disabled: boolean;
  sessionId?: string;
  onResetSession?: () => void;
  enableChart?: boolean;
  onToggleChart?: () => void;
  enableRuleProposal?: boolean;
  onToggleRuleProposal?: () => void;
}

export const PromptConsole: React.FC<PromptConsoleProps> = ({
  prompt,
  onChangePrompt,
  onSubmit,
  onAbort,
  isStreaming,
  disabled,
  sessionId,
  onResetSession,
  enableChart = false,
  onToggleChart,
  enableRuleProposal = false,
  onToggleRuleProposal,
}) => {
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      if (!isStreaming && prompt.trim() && !disabled) {
        onSubmit();
      }
    }
  };

  return (
    <div className="tactile-convex p-5 rounded-xl border border-surface-border flex flex-col space-y-4">
      {/* Header & Controls */}
      <div className="flex items-center justify-between">
        <div className="flex items-center space-x-2.5">
          <Terminal className="w-4 h-4 text-brand-400" />
          <h3 className="text-xs font-bold text-white font-mono uppercase tracking-wider">
            Operational Directive Console
          </h3>
          <span
            title={`Session ID: ${sessionId || "none"}`}
            className="inline-flex items-center space-x-1.5 px-2 py-0.5 rounded-full text-[10px] font-mono bg-cyan-950/60 text-cyan-400 border border-cyan-800/50 cursor-help"
          >
            <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse" />
            <span>Memory Active (5-Turn Window)</span>
            {sessionId && (
              <span className="text-[9px] text-cyan-500/70 border-l border-cyan-800/60 pl-1.5 ml-1">
                {sessionId.slice(0, 6)}
              </span>
            )}
          </span>
        </div>
        <div className="flex items-center space-x-3">
          {onResetSession && (
            <button
              type="button"
              onClick={onResetSession}
              disabled={isStreaming}
              title="Start a new conversational session and reset context"
              className="tactile-btn flex items-center space-x-1 px-2.5 py-1 rounded text-[11px] font-mono text-gray-400 hover:text-white border border-surface-border transition-all cursor-pointer disabled:opacity-40"
            >
              <RotateCcw className="w-3 h-3 text-gray-400" />
              <span>New Session</span>
            </button>
          )}
          <span className="text-[11px] font-mono text-gray-500">
            Ctrl+Enter to execute
          </span>
        </div>
      </div>

      {/* Input Area */}
      <div className="relative">
        <textarea
          value={prompt}
          onChange={(e) => onChangePrompt(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isStreaming}
          rows={3}
          placeholder="Enter natural language instruction for the reactive agent (e.g., 'Find Ilam and fetch its current weather')..."
          className="w-full tactile-concave rounded-lg p-3.5 text-xs text-gray-100 font-mono border border-surface-border placeholder-gray-600 focus:outline-none focus:border-brand-500/60 resize-none transition-all disabled:opacity-60"
        />
      </div>

      {/* Capability Toggles & Action Button */}
      <div className="flex items-center justify-between gap-2 pt-1 flex-wrap">
        <div className="flex items-center space-x-2">
          {onToggleChart && (
            <button
              type="button"
              onClick={onToggleChart}
              disabled={isStreaming}
              title="Explicitly request an interactive chart in the response (or type #chart)"
              className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-[11px] font-mono border transition-all cursor-pointer disabled:opacity-40 ${
                enableChart
                  ? "bg-brand-500/20 text-brand-300 border-brand-500/50 font-bold"
                  : "tactile-btn text-gray-400 hover:text-white border-surface-border"
              }`}
            >
              <BarChart3 className="w-3.5 h-3.5" />
              <span>#chart</span>
            </button>
          )}
          {onToggleRuleProposal && (
            <button
              type="button"
              onClick={onToggleRuleProposal}
              disabled={isStreaming}
              title="Enable deterministic monitoring rule proposal with human approval card (or type #rule)"
              className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-[11px] font-mono border transition-all cursor-pointer disabled:opacity-40 ${
                enableRuleProposal
                  ? "bg-amber-500/20 text-amber-300 border-amber-500/50 font-bold"
                  : "tactile-btn text-gray-400 hover:text-white border-surface-border"
              }`}
            >
              <ShieldAlert className="w-3.5 h-3.5" />
              <span>#rule</span>
            </button>
          )}
        </div>

        <div>
          {isStreaming ? (
            <button
              type="button"
              onClick={onAbort}
              className="tactile-btn flex items-center space-x-2 px-4 py-2 rounded-lg text-xs font-mono font-bold text-red-400 border border-red-500/40 hover:bg-red-500/10 cursor-pointer transition-all"
            >
              <Square className="w-3.5 h-3.5 fill-current" />
              <span>ABORT STREAM</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={onSubmit}
              disabled={disabled || !prompt.trim()}
              className="tactile-btn flex items-center space-x-2 px-5 py-2 rounded-lg text-xs font-mono font-bold text-brand-300 border border-brand-500/40 hover:text-white cursor-pointer transition-all disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <Play className="w-3.5 h-3.5 fill-current text-brand-400" />
              <span>EXECUTE MISSION</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
