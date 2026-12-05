import React, { useState } from "react";
import {
  X,
  Upload,
  FileCode2,
  CheckCircle2,
  AlertCircle,
  Loader2,
  Server,
  Key,
  CheckSquare,
  Square,
  Globe,
} from "lucide-react";
import {
  OpenAPIPreviewResponse,
  ImportOpenAPISourceOptions,
} from "../../types/workspace";

interface ImportOpenAPIModalProps {
  isOpen: boolean;
  onClose: () => void;
  workspaceName: string;
  onPreview: (file: File) => Promise<OpenAPIPreviewResponse>;
  onImport: (file: File, options: ImportOpenAPISourceOptions) => Promise<void>;
  onPreviewUrl?: (url: string) => Promise<OpenAPIPreviewResponse>;
  onImportUrl?: (url: string, options: ImportOpenAPISourceOptions) => Promise<void>;
}

export const ImportOpenAPIModal: React.FC<ImportOpenAPIModalProps> = ({
  isOpen,
  onClose,
  workspaceName,
  onPreview,
  onImport,
  onPreviewUrl,
  onImportUrl,
}) => {
  const [mode, setMode] = useState<"file" | "url">("file");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [specUrl, setSpecUrl] = useState("");
  const [preview, setPreview] = useState<OpenAPIPreviewResponse | null>(null);
  const [sourceName, setSourceName] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [authType, setAuthType] = useState("none");
  const [secretValue, setSecretValue] = useState("");
  const [selectedKeys, setSelectedKeys] = useState<Record<string, boolean>>({});
  const [isParsing, setIsParsing] = useState(false);
  const [isImporting, setIsImporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const resetState = () => {
    setSelectedFile(null);
    setSpecUrl("");
    setPreview(null);
    setSourceName("");
    setBaseUrl("");
    setAuthType("none");
    setSecretValue("");
    setSelectedKeys({});
    setError(null);
  };

  const applyPreviewResult = (res: OpenAPIPreviewResponse) => {
    setPreview(res);
    setSourceName(res.source_name);
    setBaseUrl(res.base_url);
    setAuthType(res.auth.auth_type || "none");
    const map: Record<string, boolean> = {};
    for (const ep of res.endpoints) {
      map[ep.operation_key] = true;
    }
    setSelectedKeys(map);
  };

  const handleClose = () => {
    resetState();
    onClose();
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setSelectedFile(file);
    setError(null);
    setIsParsing(true);
    try {
      const res = await onPreview(file);
      applyPreviewResult(res);
    } catch (err: unknown) {
      setPreview(null);
      setError(err instanceof Error ? err.message : "Failed to parse specification file.");
    } finally {
      setIsParsing(false);
    }
  };

  const handleFetchUrl = async () => {
    if (!onPreviewUrl || !specUrl.trim()) return;
    setError(null);
    setIsParsing(true);
    try {
      const res = await onPreviewUrl(specUrl.trim());
      applyPreviewResult(res);
    } catch (err: unknown) {
      setPreview(null);
      setError(err instanceof Error ? err.message : "Failed to fetch specification from URL.");
    } finally {
      setIsParsing(false);
    }
  };

  const toggleEndpoint = (key: string) => {
    setSelectedKeys((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const toggleAll = (checked: boolean) => {
    if (!preview) return;
    const map: Record<string, boolean> = {};
    for (const ep of preview.endpoints) {
      map[ep.operation_key] = checked;
    }
    setSelectedKeys(map);
  };

  const chosenKeys = Object.entries(selectedKeys)
    .filter(([, checked]) => checked)
    .map(([key]) => key);

  const handleImportSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!preview) return;
    if (mode === "file" && !selectedFile) return;
    if (mode === "url" && (!specUrl.trim() || !onImportUrl)) return;
    if (!sourceName.trim() || !baseUrl.trim()) {
      setError("Source Name and Base URL are required.");
      return;
    }
    if (chosenKeys.length === 0) {
      setError("Select at least one endpoint to import.");
      return;
    }

    setError(null);
    setIsImporting(true);
    const options: ImportOpenAPISourceOptions = {
      source_name: sourceName.trim(),
      base_url: baseUrl.trim(),
      selected_operation_keys: chosenKeys,
      auth_type: authType,
      header_name: preview.auth.header_name,
      param_name: preview.auth.param_name,
      placement: preview.auth.placement,
      secret_ref: preview.auth.secret_ref || undefined,
      secret_value: secretValue.trim() || undefined,
    };
    try {
      if (mode === "url" && onImportUrl) {
        await onImportUrl(specUrl.trim(), options);
      } else if (selectedFile) {
        await onImport(selectedFile, options);
      }
      handleClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Import failed.");
    } finally {
      setIsImporting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
      <div className="tactile-convex w-full max-w-2xl rounded-2xl border border-surface-border shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="px-6 py-4 border-b border-surface-border flex items-center justify-between bg-surface-card/40">
          <div className="flex items-center space-x-3">
            <div className="w-8 h-8 rounded-lg tactile-concave flex items-center justify-center text-brand-400 border border-brand-500/30">
              <FileCode2 className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-white font-mono uppercase tracking-wider">
                Import API (OpenAPI / Swagger / Postman)
              </h3>
              <p className="text-[11px] font-mono text-gray-400">
                Workspace: <span className="text-brand-300">{workspaceName}</span> · JSON, YAML, or Remote URL
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            className="text-gray-400 hover:text-white p-1 rounded-lg"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <form onSubmit={handleImportSubmit} className="p-6 overflow-y-auto flex-1 flex flex-col space-y-5">
          {error && (
            <div className="p-3 rounded-lg bg-red-950/30 border border-red-500/40 text-red-300 text-xs font-mono flex items-center space-x-2">
              <AlertCircle className="w-4 h-4 shrink-0 text-red-400" />
              <span>{error}</span>
            </div>
          )}

          {/* Mode Switcher: File Upload vs Remote URL */}
          <div className="flex items-center space-x-2 font-mono text-xs">
            <button
              type="button"
              onClick={() => {
                setMode("file");
                setPreview(null);
                setError(null);
              }}
              className={`px-3 py-1.5 rounded-lg border flex items-center space-x-1.5 cursor-pointer ${
                mode === "file"
                  ? "bg-brand-500/20 border-brand-500/50 text-white font-bold"
                  : "bg-surface-base border-surface-border text-gray-400 hover:text-white"
              }`}
            >
              <Upload className="w-3.5 h-3.5" />
              <span>Upload File</span>
            </button>
            {onPreviewUrl && (
              <button
                type="button"
                onClick={() => {
                  setMode("url");
                  setPreview(null);
                  setError(null);
                }}
                className={`px-3 py-1.5 rounded-lg border flex items-center space-x-1.5 cursor-pointer ${
                  mode === "url"
                    ? "bg-brand-500/20 border-brand-500/50 text-white font-bold"
                    : "bg-surface-base border-surface-border text-gray-400 hover:text-white"
                }`}
              >
                <Globe className="w-3.5 h-3.5" />
                <span>Import from URL</span>
              </button>
            )}
          </div>

          {mode === "file" ? (
            <label className="tactile-concave border border-dashed border-surface-border hover:border-brand-500/50 rounded-xl p-5 flex flex-col items-center justify-center cursor-pointer transition-colors text-center">
              {isParsing ? (
                <div className="flex items-center space-x-2 text-brand-300 font-mono text-xs">
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Parsing specification...</span>
                </div>
              ) : (
                <>
                  <Upload className="w-6 h-6 text-brand-400 mb-2" />
                  <span className="text-xs font-mono text-gray-200 font-semibold">
                    {selectedFile ? selectedFile.name : "Choose OpenAPI 3.x / Swagger 2.0 / Postman v2.1 (.json, .yaml, .yml)"}
                  </span>
                  <span className="text-[11px] font-mono text-gray-500 mt-1">
                    Dry-run preview runs automatically before saving
                  </span>
                </>
              )}
              <input
                type="file"
                accept=".json,.yaml,.yml"
                onChange={handleFileChange}
                className="hidden"
              />
            </label>
          ) : (
            <div className="flex items-center space-x-2">
              <input
                type="url"
                value={specUrl}
                onChange={(e) => setSpecUrl(e.target.value)}
                placeholder="https://api.example.com/openapi.json"
                className="flex-1 px-3 py-2.5 rounded-lg bg-surface-base border border-surface-border text-white text-xs font-mono"
              />
              <button
                type="button"
                onClick={handleFetchUrl}
                disabled={isParsing || !specUrl.trim()}
                className="tactile-btn px-4 py-2.5 rounded-lg text-xs font-mono font-bold text-brand-300 border border-brand-500/40 bg-brand-500/10 hover:text-white disabled:opacity-40 flex items-center space-x-1.5"
              >
                {isParsing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Globe className="w-3.5 h-3.5" />}
                <span>Fetch Spec</span>
              </button>
            </div>
          )}

          {/* Preview Section */}
          {preview && (
            <div className="flex flex-col space-y-4">
              {preview.warnings.length > 0 && (
                <div className="p-3 rounded-lg bg-amber-950/20 border border-amber-500/30 text-amber-300 text-[11px] font-mono space-y-1">
                  {preview.warnings.map((w, i) => (
                    <div key={i}>• {w}</div>
                  ))}
                </div>
              )}

              {/* Source & Auth Override Fields */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 font-mono text-xs">
                <div>
                  <label className="block text-[10px] text-gray-400 uppercase mb-1 flex items-center space-x-1">
                    <Server className="w-3 h-3" />
                    <span>API Source Name</span>
                  </label>
                  <input
                    type="text"
                    value={sourceName}
                    onChange={(e) => setSourceName(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                    required
                  />
                </div>

                <div>
                  <label className="block text-[10px] text-gray-400 uppercase mb-1">
                    Base URL
                  </label>
                  <input
                    type="text"
                    value={baseUrl}
                    onChange={(e) => setBaseUrl(e.target.value)}
                    placeholder="https://api.example.com"
                    className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                    required
                  />
                </div>

                <div>
                  <label className="block text-[10px] text-gray-400 uppercase mb-1 flex items-center space-x-1">
                    <Key className="w-3 h-3" />
                    <span>Auth Type (Inferred: {preview.auth.auth_type})</span>
                  </label>
                  <select
                    value={authType}
                    onChange={(e) => setAuthType(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                  >
                    <option value="none">none</option>
                    <option value="api_key">api_key</option>
                    <option value="bearer">bearer</option>
                  </select>
                </div>

                {authType !== "none" && (
                  <div>
                    <label className="block text-[10px] text-gray-400 uppercase mb-1">
                      API Key / Token (Optional)
                    </label>
                    <input
                      type="password"
                      value={secretValue}
                      onChange={(e) => setSecretValue(e.target.value)}
                      placeholder={preview.auth.secret_ref || "Paste token or configure later"}
                      className="w-full px-3 py-2 rounded-lg bg-surface-base border border-surface-border text-white text-xs"
                    />
                  </div>
                )}
              </div>

              {/* Endpoints Selection List */}
              <div className="flex flex-col space-y-2">
                <div className="flex items-center justify-between text-xs font-mono">
                  <span className="text-gray-300 font-bold">
                    Detected Endpoints ({chosenKeys.length}/{preview.endpoints.length} selected)
                  </span>
                  <div className="flex items-center space-x-3 text-[11px]">
                    <button
                      type="button"
                      onClick={() => toggleAll(true)}
                      className="text-brand-300 hover:text-white"
                    >
                      Select All
                    </button>
                    <button
                      type="button"
                      onClick={() => toggleAll(false)}
                      className="text-gray-400 hover:text-white"
                    >
                      Deselect All
                    </button>
                  </div>
                </div>

                <div className="max-h-56 overflow-y-auto space-y-2 pr-1">
                  {preview.endpoints.map((ep) => {
                    const checked = !!selectedKeys[ep.operation_key];
                    return (
                      <div
                        key={ep.operation_key}
                        onClick={() => toggleEndpoint(ep.operation_key)}
                        className={`p-3 rounded-lg border cursor-pointer transition-colors flex items-start justify-between gap-3 font-mono ${
                          checked
                            ? "bg-brand-500/10 border-brand-500/40"
                            : "bg-surface-base border-surface-border opacity-60"
                        }`}
                      >
                        <div className="flex items-start space-x-2.5 min-w-0">
                          {checked ? (
                            <CheckSquare className="w-4 h-4 text-brand-400 shrink-0 mt-0.5" />
                          ) : (
                            <Square className="w-4 h-4 text-gray-500 shrink-0 mt-0.5" />
                          )}
                          <div className="min-w-0">
                            <div className="flex items-center space-x-2">
                              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-surface-card text-emerald-300 border border-surface-border">
                                {ep.http_method}
                              </span>
                              <span className="text-xs text-white font-semibold truncate">
                                {ep.operation_key}
                              </span>
                            </div>
                            <div className="text-[11px] text-gray-400 truncate mt-0.5">
                              {ep.path} — {ep.name}
                            </div>
                          </div>
                        </div>

                        <div className="text-[10px] text-gray-400 shrink-0 text-right">
                          <div>{ep.parameters.length} param(s)</div>
                          {ep.has_request_body && <div className="text-amber-300">+ body</div>}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {/* Footer */}
          <div className="pt-3 border-t border-surface-border flex items-center justify-end space-x-3">
            <button
              type="button"
              onClick={handleClose}
              className="tactile-btn px-4 py-2 rounded-lg text-xs font-mono text-gray-300 border border-surface-border"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!preview || isImporting || chosenKeys.length === 0}
              className="tactile-btn px-4 py-2 rounded-lg text-xs font-mono font-bold text-white bg-brand-600/80 border border-brand-500 disabled:opacity-40 flex items-center space-x-2"
            >
              {isImporting ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Importing...</span>
                </>
              ) : (
                <>
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  <span>Import {chosenKeys.length} Endpoint(s)</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
