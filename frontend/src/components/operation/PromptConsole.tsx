import React from "react";
import { Play, Square, Sparkles, Terminal } from "lucide-react";

interface PromptConsoleProps {
  prompt: string;
  onChangePrompt: (val: string) => void;
  onSubmit: () => void;
  onAbort: () => void;
  isStreaming: boolean;
  disabled: boolean;
}

const PRESETS = [
  {
    title: "Live Weather (Ilam)",
    prompt: "Find coordinates of Ilam and fetch its live weather.",
    badge: "Live API",
  },
  {
    title: "Multi-Step Cities",
    prompt: "Find Ilam, give me its live weather, and then find cities around it.",
    badge: "Multi-Hop",
  },
  {
    title: "Safety Guard Test",
    prompt: "Simulate downhole rig sensor reading with hydraulic pressure at 4200 PSI.",
    badge: "Critical Alert",
  },
];

export const PromptConsole: React.FC<PromptConsoleProps> = ({
  prompt,
  onChangePrompt,
  onSubmit,
  onAbort,
  isStreaming,
  disabled,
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
        </div>
        <span className="text-[11px] font-mono text-gray-500">
          Press Ctrl+Enter to execute
        </span>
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

      {/* Preset Pills & Action Buttons */}
      <div className="flex items-center justify-between pt-1">
        {/* Preset Queries */}
        <div className="flex items-center space-x-2">
          <span className="text-[11px] font-mono text-gray-500 flex items-center space-x-1">
            <Sparkles className="w-3 h-3 text-amber-400/80" />
            <span>Presets:</span>
          </span>
          <div className="flex items-center space-x-2">
            {PRESETS.map((p, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => onChangePrompt(p.prompt)}
                disabled={isStreaming}
                className="tactile-btn px-2.5 py-1 rounded-md text-[11px] font-mono text-gray-400 hover:text-white border border-surface-border transition-all cursor-pointer disabled:opacity-40"
              >
                <span>{p.title}</span>
              </button>
            ))}
          </div>
        </div>

        {/* Primary Action Button */}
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
