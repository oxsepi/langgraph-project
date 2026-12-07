import React, { useEffect, useState } from "react";
import { X, Cpu, CheckCircle2, AlertCircle, Loader2, Key, Zap } from "lucide-react";
import {
  LLMConfigItem,
  LLMConfigPayload,
  LLMProviderType,
  LLMTestResponse,
} from "../../types/workspace";

interface LLMSettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  workspaceName: string;
  currentConfig?: LLMConfigItem | null;
  onSave: (config: LLMConfigPayload) => Promise<void>;
  onTest: (config: LLMConfigPayload) => Promise<LLMTestResponse>;
}

const PROVIDER_OPTIONS: Array<{
  id: LLMProviderType;
  label: string;
  baseUrl: string;
  defaultModel: string;
  models: string[];
  requiresKey: boolean;
  defaultSecretRef: string;
}> = [
  {
    id: "lm_studio",
    label: "LM Studio (Local)",
    baseUrl: "http://127.0.0.1:1234/v1",
    defaultModel: "qwen2.5-coder-7b-instruct",
    models: ["qwen2.5-coder-7b-instruct", "qwen/qwen2.5-coder-14b", "deepseek-r1-distill-qwen-7b"],
    requiresKey: false,
    defaultSecretRef: "",
  },
  {
    id: "ollama",
    label: "Ollama (Local)",
    baseUrl: "http://127.0.0.1:11434/v1",
    defaultModel: "qwen2.5:7b",
    models: ["qwen2.5:7b", "llama3.1:8b", "mistral:7b"],
    requiresKey: false,
    defaultSecretRef: "",
  },
  {
    id: "gemini",
    label: "Google Gemini",
    baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai/",
    defaultModel: "gemini-2.5-flash",
    models: ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"],
    requiresKey: true,
    defaultSecretRef: "GEMINI_API_KEY",
  },
  {
    id: "groq",
    label: "Groq Cloud",
    baseUrl: "https://api.groq.com/openai/v1",
    defaultModel: "llama-3.3-70b-versatile",
    models: ["llama-3.3-70b-versatile", "qwen-qwq-32b", "llama-3.1-8b-instant"],
    requiresKey: true,
    defaultSecretRef: "GROQ_API_KEY",
  },
  {
    id: "openrouter",
    label: "OpenRouter",
    baseUrl: "https://openrouter.ai/api/v1",
    defaultModel: "google/gemini-2.5-flash",
    models: ["google/gemini-2.5-flash", "openai/gpt-4o-mini", "anthropic/claude-3.5-sonnet"],
    requiresKey: true,
    defaultSecretRef: "OPENROUTER_API_KEY",
  },
  {
    id: "openai",
    label: "OpenAI",
    baseUrl: "https://api.openai.com/v1",
    defaultModel: "gpt-4o-mini",
    models: ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"],
    requiresKey: true,
    defaultSecretRef: "OPENAI_API_KEY",
  },
  {
    id: "custom",
    label: "Custom",
    baseUrl: "http://127.0.0.1:1234/v1",
    defaultModel: "gpt-4o-mini",
    models: [],
    requiresKey: false,
    defaultSecretRef: "CUSTOM_LLM_API_KEY",
  },
];

export const LLMSettingsModal: React.FC<LLMSettingsModalProps> = ({
  isOpen,
  onClose,
  workspaceName,
  currentConfig,
  onSave,
  onTest,
}) => {
  const [provider, setProvider] = useState<LLMProviderType>("lm_studio");
  const [modelName, setModelName] = useState("qwen2.5-coder-7b-instruct");
  const [baseUrl, setBaseUrl] = useState("http://127.0.0.1:1234/v1");
  const [temperature, setTemperature] = useState("0");
  const [secretRef, setSecretRef] = useState("");
  const [apiKeyValue, setApiKeyValue] = useState("");
  const [isTesting, setIsTesting] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [testResult, setTestResult] = useState<LLMTestResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    const p = (currentConfig?.provider as LLMProviderType) || "lm_studio";
    const preset = PROVIDER_OPTIONS.find((opt) => opt.id === p) || PROVIDER_OPTIONS[0];
    setProvider(preset.id);
    setModelName(currentConfig?.model_name || preset.defaultModel);
    setBaseUrl(currentConfig?.base_url || preset.baseUrl);
    setTemperature(String(currentConfig?.temperature ?? 0));
    setSecretRef(currentConfig?.api_key_secret_ref || preset.defaultSecretRef);
    setApiKeyValue("");
    setTestResult(null);
    setError(null);
  }, [isOpen, currentConfig]);

  if (!isOpen) return null;

  const activePreset = PROVIDER_OPTIONS.find((opt) => opt.id === provider) || PROVIDER_OPTIONS[0];

  const handleSelectProvider = (next: LLMProviderType) => {
    const preset = PROVIDER_OPTIONS.find((opt) => opt.id === next) || PROVIDER_OPTIONS[0];
    setProvider(next);
    setBaseUrl(preset.baseUrl);
    setModelName(preset.defaultModel);
    setSecretRef(preset.defaultSecretRef);
    setApiKeyValue("");
    setTestResult(null);
    setError(null);
  };

  const buildPayload = (): LLMConfigPayload => ({
    provider,
    model_name: modelName.trim() || activePreset.defaultModel,
    base_url: baseUrl.trim() || activePreset.baseUrl,
    temperature: Math.max(0, Math.min(2, parseFloat(temperature) || 0)),
    api_key_secret_ref: secretRef.trim() || activePreset.defaultSecretRef || undefined,
    api_key_value: apiKeyValue.trim() || undefined,
  });

  const handleTest = async () => {
    setIsTesting(true);
    setTestResult(null);
    setError(null);
    try {
      const res = await onTest(buildPayload());
      setTestResult(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Connection test failed.");
    } finally {
      setIsTesting(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSaving(true);
    setError(null);
    try {
      await onSave(buildPayload());
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save LLM settings.");
    } finally {
      setIsSaving(false);
    }
  };

  const isSameProviderWithKey =
    currentConfig?.provider === provider && Boolean(currentConfig?.has_api_key);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md overflow-y-auto">
      <div className="tactile-convex w-full max-w-xl rounded-2xl border border-surface-border p-6 shadow-2xl flex flex-col space-y-4 my-8">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-surface-border pb-3">
          <div className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-lg tactile-concave flex items-center justify-center text-brand-400 border border-brand-500/20">
              <Cpu className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-xs font-bold text-white font-mono uppercase tracking-wider">
                Dynamic LLM Provider & Model
              </h3>
              <p className="text-[11px] font-mono text-gray-400">
                Workspace: <span className="text-brand-300 font-semibold">{workspaceName}</span>
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg tactile-btn text-gray-400 hover:text-white cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Provider Selector */}
        <div className="flex flex-col space-y-1.5">
          <label className="text-[10px] font-mono uppercase font-bold text-gray-400">
            Select Provider
          </label>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {PROVIDER_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => handleSelectProvider(opt.id)}
                className={`px-2.5 py-2 rounded-xl text-[11px] font-mono font-bold border transition-all cursor-pointer text-center ${
                  provider === opt.id
                    ? "bg-brand-500/20 text-brand-300 border-brand-500/50"
                    : "tactile-concave text-gray-400 border-surface-border hover:text-white"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <form onSubmit={handleSave} className="flex flex-col space-y-3.5">
          {/* Model Name + Quick Presets */}
          <div className="flex flex-col space-y-1.5">
            <label className="text-[10px] font-mono uppercase font-bold text-gray-400">
              Model Name *
            </label>
            <input
              type="text"
              value={modelName}
              onChange={(e) => setModelName(e.target.value)}
              placeholder={activePreset.defaultModel}
              className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
              required
            />
            {activePreset.models.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-0.5">
                {activePreset.models.map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setModelName(m)}
                    className={`px-2 py-0.5 rounded text-[10px] font-mono border cursor-pointer ${
                      modelName === m
                        ? "bg-brand-500/15 text-brand-300 border-brand-500/40"
                        : "bg-surface-base text-gray-400 border-surface-border hover:text-white"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Base URL & Temperature */}
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <div className="sm:col-span-3 flex flex-col space-y-1">
              <label className="text-[10px] font-mono uppercase font-bold text-gray-400">
                API Base URL
              </label>
              <input
                type="text"
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder={activePreset.baseUrl}
                className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
              />
            </div>

            <div className="flex flex-col space-y-1">
              <label className="text-[10px] font-mono uppercase font-bold text-gray-400">
                Temp (0-2)
              </label>
              <input
                type="number"
                min={0}
                max={2}
                step={0.1}
                value={temperature}
                onChange={(e) => setTemperature(e.target.value)}
                className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono text-white border border-surface-border outline-none"
              />
            </div>
          </div>

          {/* API Key Section (for cloud or custom providers) */}
          {(activePreset.requiresKey || provider === "custom") && (
            <div className="tactile-concave p-3.5 rounded-xl border border-surface-border flex flex-col space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-mono uppercase font-bold text-gray-300 flex items-center space-x-1.5">
                  <Key className="w-3.5 h-3.5 text-emerald-400" />
                  <span>API Key (stored in .env only, never in DB)</span>
                </span>
                {isSameProviderWithKey && (
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                    Key configured
                  </span>
                )}
              </div>

              <input
                type="password"
                value={apiKeyValue}
                onChange={(e) => setApiKeyValue(e.target.value)}
                placeholder={
                  isSameProviderWithKey
                    ? "Leave blank to keep existing key, or paste a new key..."
                    : "Paste your API key here..."
                }
                className="tactile-convex rounded-lg px-3 py-2 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none"
              />

              <div className="flex flex-col space-y-1">
                <label className="text-[10px] font-mono text-gray-500">
                  Environment Variable Name
                </label>
                <input
                  type="text"
                  value={secretRef}
                  onChange={(e) => setSecretRef(e.target.value)}
                  placeholder={activePreset.defaultSecretRef || "CUSTOM_LLM_API_KEY"}
                  className="tactile-convex rounded-lg px-2.5 py-1.5 text-[11px] font-mono text-brand-300 border border-surface-border bg-surface-base outline-none"
                />
              </div>
            </div>
          )}

          {/* Test Result Banner */}
          {testResult && (
            <div
              className={`p-3 rounded-xl border text-xs font-mono flex items-start space-x-2 ${
                testResult.ok
                  ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                  : "bg-red-500/10 border-red-500/30 text-red-300"
              }`}
            >
              {testResult.ok ? (
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              ) : (
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              )}
              <div className="min-w-0">
                {testResult.ok ? (
                  <span>
                    Connected to {testResult.provider} ({testResult.model_name}) in{" "}
                    {testResult.latency_ms}ms — Reply: "{testResult.reply_preview}"
                  </span>
                ) : (
                  <span className="break-words">Connection failed: {testResult.error}</span>
                )}
              </div>
            </div>
          )}

          {error && (
            <div className="p-2.5 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-mono flex items-center space-x-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* Actions */}
          <div className="flex items-center justify-between pt-3 border-t border-surface-border">
            <button
              type="button"
              onClick={handleTest}
              disabled={isTesting || isSaving}
              className="tactile-btn px-3.5 py-2 rounded-xl text-xs font-mono text-brand-300 hover:text-white border border-brand-500/30 flex items-center space-x-1.5 cursor-pointer disabled:opacity-50"
            >
              {isTesting ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Zap className="w-3.5 h-3.5" />
              )}
              <span>Test Connection</span>
            </button>

            <div className="flex items-center space-x-2">
              <button
                type="button"
                onClick={onClose}
                disabled={isSaving}
                className="px-4 py-2 rounded-xl tactile-btn text-xs font-mono text-gray-400 hover:text-white cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isSaving}
                className="px-4 py-2 rounded-xl text-xs font-mono font-bold text-black bg-brand-400 hover:bg-brand-300 disabled:opacity-50 flex items-center space-x-1.5 cursor-pointer"
              >
                {isSaving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Cpu className="w-3.5 h-3.5" />}
                <span>Save & Switch</span>
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};
