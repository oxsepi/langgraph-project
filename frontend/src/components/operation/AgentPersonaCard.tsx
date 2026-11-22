import React, { useState, useEffect } from "react";
import { Bot, Sparkles, Check, Loader2, ChevronDown, ChevronUp, RotateCcw } from "lucide-react";
import { WorkspaceItem } from "../../types/workspace";

interface AgentPersonaCardProps {
  workspace: WorkspaceItem | undefined;
  onSavePrompt: (prompt: string) => Promise<void>;
}

const PRESETS = [
  {
    name: "Crypto & Markets Analyst",
    prompt:
      "You are a specialized financial and cryptocurrency trading analyst. You have access to real-time market data tools. Always format trading pairs as ticker symbols (e.g. ETHUSDT, BTCUSDT for Binance or API Ninjas). When multiple assets or coins are requested, call the tools for each asset and report the full market metrics for ALL requested assets in your final answer; never omit earlier results. If an API tool indicates that an endpoint requires a paid subscription, inform the user clearly instead of repeating the request. Present concise, structured market metrics and trends.",
  },
  {
    name: "Rig & Telemetry Engineer",
    prompt:
      "You are a petroleum and drilling operations telemetry expert. You monitor downhole sensor strings, hydraulic pressures, drill rotational speed, and temperature metrics. When multiple sensors or parameters are queried, report telemetry for all requested metrics. Alert immediately if critical pressure or heat safety thresholds are breached.",
  },
  {
    name: "General Engineering Assistant",
    prompt:
      "You are an autonomous engineering and operations AI assistant. You have access to dynamic API tools mounted to this workspace. When answering questions, call the appropriate tools. You may call multiple distinct tools if needed. When multiple metrics or items are queried, you must invoke tools for all and deliver a complete consolidated synthesis covering all requested items in your final response. If a tool call returns an unauthorized or premium error, do not retry; explain the service restriction clearly to the user.",
  },
];

export const AgentPersonaCard: React.FC<AgentPersonaCardProps> = ({
  workspace,
  onSavePrompt,
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const [customPrompt, setCustomPrompt] = useState(workspace?.system_prompt || "");
  const [isSaving, setIsSaving] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);

  useEffect(() => {
    setCustomPrompt(workspace?.system_prompt || "");
  }, [workspace?.system_prompt]);

  const handleSave = async () => {
    if (!workspace) return;
    setIsSaving(true);
    setSavedSuccess(false);
    try {
      await onSavePrompt(customPrompt);
      setSavedSuccess(true);
      setTimeout(() => setSavedSuccess(false), 2500);
    } finally {
      setIsSaving(false);
    }
  };

  const handleApplyPreset = (presetPrompt: string) => {
    setCustomPrompt(presetPrompt);
  };

  const handleResetToDefault = () => {
    setCustomPrompt("");
  };

  const isCustomized = Boolean(workspace?.system_prompt?.trim());

  return (
    <div className="tactile-convex rounded-xl border border-surface-border overflow-hidden transition-all">
      {/* Header Banner */}
      <div
        onClick={() => setIsOpen(!isOpen)}
        className="p-4 flex items-center justify-between cursor-pointer hover:bg-surface-subtle/30 transition-colors"
      >
        <div className="flex items-center space-x-3">
          <div className="w-8 h-8 rounded-lg tactile-concave flex items-center justify-center text-purple-400 border border-purple-500/20">
            <Bot className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center space-x-2">
              <h3 className="text-xs font-bold text-white font-mono tracking-wide uppercase">
                Agent Directive & System Persona
              </h3>
              <span
                className={`text-[9px] font-mono px-2 py-0.5 rounded-full border ${
                  isCustomized
                    ? "bg-purple-500/10 text-purple-300 border-purple-500/30"
                    : "bg-surface-subtle text-gray-400 border-surface-border"
                }`}
              >
                {isCustomized ? "Customized" : "Default Assistant"}
              </span>
            </div>
            <p className="text-[11px] text-gray-400 font-mono mt-0.5">
              Defines model identity, self-correction rules, and parameter formatting for this workspace.
            </p>
          </div>
        </div>

        <div className="flex items-center space-x-2">
          {savedSuccess && (
            <span className="text-[11px] font-mono text-emerald-400 flex items-center space-x-1">
              <Check className="w-3.5 h-3.5 text-emerald-400" />
              <span>Saved</span>
            </span>
          )}
          {isOpen ? (
            <ChevronUp className="w-4 h-4 text-gray-400" />
          ) : (
            <ChevronDown className="w-4 h-4 text-gray-400" />
          )}
        </div>
      </div>

      {/* Expanded Directive Editor */}
      {isOpen && (
        <div className="p-4 pt-1 border-t border-surface-border/60 bg-surface-base/50 flex flex-col space-y-3.5">
          {/* Quick Presets */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 bg-surface-base/80 p-2.5 rounded-xl border border-surface-border">
            <div className="flex items-center space-x-1.5 text-gray-400 shrink-0">
              <Sparkles className="w-3.5 h-3.5 text-purple-400" />
              <span className="text-[10px] font-mono font-bold uppercase">Presets:</span>
            </div>

            <div className="flex items-center space-x-1.5 flex-wrap gap-y-1">
              {PRESETS.map((p) => (
                <button
                  key={p.name}
                  type="button"
                  onClick={() => handleApplyPreset(p.prompt)}
                  className="text-[10px] font-mono px-2.5 py-1 rounded bg-surface-subtle hover:bg-surface-border text-gray-300 border border-surface-border cursor-pointer transition-colors"
                >
                  {p.name}
                </button>
              ))}
              <button
                type="button"
                onClick={handleResetToDefault}
                className="text-[10px] font-mono px-2 py-1 rounded bg-red-500/10 hover:bg-red-500/20 text-red-400 border border-red-500/30 flex items-center space-x-1 cursor-pointer transition-colors"
                title="Clear custom prompt and restore default"
              >
                <RotateCcw className="w-3 h-3" />
                <span>Reset</span>
              </button>
            </div>
          </div>

          {/* Text Area */}
          <div className="flex flex-col space-y-1">
            <label className="text-[10px] font-mono uppercase text-gray-400 font-bold">
              Custom Prompt Instructions (Injected into ReAct Agent Reasoning)
            </label>
            <textarea
              value={customPrompt}
              onChange={(e) => setCustomPrompt(e.target.value)}
              placeholder="e.g. You are a specialized crypto trading agent. Always map ETH to ETHUSDT and verify responses before answering..."
              rows={4}
              className="tactile-concave rounded-xl p-3 text-xs font-mono text-gray-200 border border-surface-border focus:border-purple-500 outline-none resize-none leading-relaxed"
            />
          </div>

          {/* Footer Save Row */}
          <div className="flex items-center justify-between pt-1">
            <span className="text-[10px] font-mono text-gray-500">
              Changes apply immediately to subsequent queries in this workspace.
            </span>

            <button
              type="button"
              onClick={handleSave}
              disabled={isSaving || !workspace}
              className="px-4 py-1.5 rounded-lg text-xs font-mono font-bold text-white bg-purple-600 hover:bg-purple-500 disabled:opacity-50 flex items-center space-x-1.5 cursor-pointer shadow-lg shadow-purple-600/20 transition-all"
            >
              {isSaving ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Check className="w-3.5 h-3.5" />
              )}
              <span>Save Persona</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
