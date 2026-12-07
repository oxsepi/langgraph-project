import React, { useState } from "react";
import {
  X,
  Plus,
  ShieldCheck,
  Server,
  Key,
  Globe,
  Lock,
  Layers,
  AlertCircle,
  Loader2,
  Sparkles,
} from "lucide-react";
import { CreateAPISourcePayload } from "../../types/workspace";

interface RegisterSourceModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (payload: CreateAPISourcePayload) => Promise<void>;
  workspaceName: string;
}

export const RegisterSourceModal: React.FC<RegisterSourceModalProps> = ({
  isOpen,
  onClose,
  onSubmit,
  workspaceName,
}) => {
  const [activeTab, setActiveTab] = useState<"source" | "auth" | "endpoint" | "rule">("source");

  // Source Profile
  const [sourceName, setSourceName] = useState("");
  const [baseUrl, setBaseUrl] = useState("https://");
  const [version, setVersion] = useState("v1");
  const [description, setDescription] = useState("");

  // Auth Config
  const [authType, setAuthType] = useState<"none" | "api_key" | "bearer" | "basic" | "oauth2">("none");
  const [headerName, setHeaderName] = useState("X-API-Key");
  const [paramName, setParamName] = useState("appid");
  const [placement, setPlacement] = useState<"header" | "query">("header");
  const [authUsername, setAuthUsername] = useState("");
  const [oauthTokenUrl, setOauthTokenUrl] = useState("");
  const [oauthClientId, setOauthClientId] = useState("");
  const [oauthScope, setOauthScope] = useState("");
  const [secretKey, setSecretKey] = useState("");
  const [secretRef, setSecretRef] = useState("");

  // Endpoint Details
  const [operationKey, setOperationKey] = useState("");
  const [endpointName, setEndpointName] = useState("");
  const [httpMethod, setHttpMethod] = useState("GET");
  const [endpointPath, setEndpointPath] = useState("/");
  const [endpointDesc, setEndpointDesc] = useState("");
  const [param1Name, setParam1Name] = useState("");
  const [param1Type, setParam1Type] = useState<"string" | "number">("string");
  const [param1Required, setParam1Required] = useState(false);

  // Safety Rule
  const [enableRule, setEnableRule] = useState(false);
  const [ruleMetricKey, setRuleMetricKey] = useState("");
  const [ruleOperator, setRuleOperator] = useState(">");
  const [ruleThreshold, setRuleThreshold] = useState("4000");
  const [ruleSeverity, setRuleSeverity] = useState<"WARNING" | "CRITICAL">("CRITICAL");
  const [ruleMessage, setRuleMessage] = useState("");

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const loadPreset = (type: "openweather" | "rig_telemetry" | "open_meteo" | "api_ninjas") => {
    if (type === "api_ninjas") {
      setSourceName("API Ninjas Financial");
      setBaseUrl("https://api.api-ninjas.com");
      setVersion("v1");
      setDescription("High performance financial market and stock quote API.");
      setAuthType("api_key");
      setPlacement("header");
      setHeaderName("X-Api-Key");
      setSecretRef("NINJAS_API_KEY");
      setSecretKey("habVGzyppTqcOCUjDkCUrGhhQxRvGb4grW4wl49O");
      setOperationKey("get_current_stock_price");
      setEndpointName("Stock Price Real-time Telemetry");
      setHttpMethod("GET");
      setEndpointPath("/v1/stockprice");
      setEndpointDesc("Fetch live stock price and trading volume for a ticker symbol (e.g. AAPL, TSLA).");
      setParam1Name("ticker");
      setParam1Type("string");
      setParam1Required(true);
      setEnableRule(false);
    } else if (type === "openweather") {
      setSourceName("OpenWeatherMap Live API");
      setBaseUrl("https://api.openweathermap.org");
      setVersion("v2.5");
      setDescription("Global commercial meteorological service delivering current temperature and forecasts.");
      setAuthType("api_key");
      setPlacement("query");
      setParamName("appid");
      setHeaderName("X-API-Key");
      setSecretRef("OPENWEATHER_API_KEY");
      setSecretKey("demo_openweather_key_token_123");
      setOperationKey("get_openweathermap_current");
      setEndpointName("OpenWeather Current City Conditions");
      setHttpMethod("GET");
      setEndpointPath("/data/2.5/weather");
      setEndpointDesc("Fetch live weather conditions and temperature for a target city using OpenWeatherMap.");
      setParam1Name("q");
      setParam1Type("string");
      setParam1Required(true);
      setEnableRule(true);
      setRuleMetricKey("temp");
      setRuleOperator(">");
      setRuleThreshold("50");
      setRuleSeverity("WARNING");
      setRuleMessage("Ambient temperature exceeded extreme 50 C heat threshold.");
    } else if (type === "rig_telemetry") {
      setSourceName("Industrial Rig SCADA Hub");
      setBaseUrl("https://scada.drilling.internal");
      setVersion("v1");
      setDescription("High-frequency telemetry stream from drilling borehole sensor arrays.");
      setAuthType("bearer");
      setSecretRef("RIG_SCADA_TOKEN");
      setSecretKey("rig_bearer_token_xyz987");
      setOperationKey("read_downhole_telemetry");
      setEndpointName("Downhole Pressure & Temperature Stream");
      setHttpMethod("GET");
      setEndpointPath("/v1/telemetry/downhole");
      setEndpointDesc("Retrieve downhole sensor readings including hydraulic pressure, temperature, and RPM.");
      setParam1Name("sensor_id");
      setParam1Type("string");
      setParam1Required(true);
      setEnableRule(true);
      setRuleMetricKey("pressure_psi");
      setRuleOperator(">");
      setRuleThreshold("4000");
      setRuleSeverity("CRITICAL");
      setRuleMessage("Hydraulic downhole pressure exceeded critical 4000 PSI threshold!");
    } else {
      setSourceName("Open-Meteo Public Weather");
      setBaseUrl("https://api.open-meteo.com");
      setVersion("v1");
      setDescription("Free and open-source weather forecasting API requiring zero authentication keys.");
      setAuthType("none");
      setOperationKey("fetch_openmeteo_forecast");
      setEndpointName("Open-Meteo Hourly Forecast");
      setHttpMethod("GET");
      setEndpointPath("/v1/forecast");
      setEndpointDesc("Retrieve temperature and windspeed forecasts for latitude and longitude.");
      setParam1Name("latitude");
      setParam1Type("number");
      setParam1Required(true);
      setEnableRule(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sourceName.trim() || !baseUrl.trim()) {
      setError("Source Name and Base URL are required.");
      return;
    }

    setIsSubmitting(true);
    setError(null);

    try {
      const payload: CreateAPISourcePayload = {
        name: sourceName.trim(),
        base_url: baseUrl.trim(),
        version: version.trim() || undefined,
        description: description.trim() || undefined,
        auth: {
          auth_type: authType,
          header_name: headerName.trim() || undefined,
          param_name: paramName.trim() || undefined,
          placement: placement,
          username: authType === "basic" ? authUsername.trim() || undefined : undefined,
          token_url: authType === "oauth2" ? oauthTokenUrl.trim() || undefined : undefined,
          client_id: authType === "oauth2" ? oauthClientId.trim() || undefined : undefined,
          scope: authType === "oauth2" ? oauthScope.trim() || undefined : undefined,
          secret_ref: secretRef.trim() || undefined,
          secret_value: secretKey.trim() || undefined,
        },
        initial_endpoints: operationKey.trim()
          ? [
              {
                operation_key: operationKey.trim(),
                name: endpointName.trim() || operationKey.trim(),
                http_method: httpMethod,
                path: endpointPath.trim() || "/",
                description: endpointDesc.trim() || undefined,
                parameters: param1Name.trim()
                  ? [
                      {
                        name: param1Name.trim(),
                        location: "query",
                        data_type: param1Type,
                        is_required: param1Required,
                      },
                    ]
                  : [],
              },
            ]
          : [],
        initial_rules:
          enableRule && ruleMetricKey.trim()
            ? [
                {
                  metric_key: ruleMetricKey.trim(),
                  name: `${sourceName.trim()} Safety Rule`,
                  operator: ruleOperator,
                  threshold: parseFloat(ruleThreshold) || ruleThreshold,
                  severity: ruleSeverity,
                  message:
                    ruleMessage.trim() ||
                    `Safety rule triggered on ${ruleMetricKey.trim()} ${ruleOperator} ${ruleThreshold}`,
                },
              ]
            : [],
      };

      await onSubmit(payload);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to register API Source");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md overflow-y-auto">
      <div className="tactile-convex w-full max-w-2xl rounded-2xl border border-surface-border p-6 shadow-2xl flex flex-col space-y-5 animate-in fade-in duration-200 my-8">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-surface-border pb-3">
          <div className="flex items-center space-x-3">
            <div className="w-9 h-9 rounded-lg tactile-concave flex items-center justify-center text-brand-400 border border-brand-500/20">
              <Server className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-white font-mono uppercase tracking-wider">
                Register API Source & Credentials
              </h3>
              <p className="text-[11px] font-mono text-gray-400">
                Workspace Scope: <span className="text-brand-300 font-semibold">{workspaceName}</span>
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            className="p-1.5 rounded-lg tactile-btn text-gray-400 hover:text-white cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Quick Presets Bar */}
        <div className="flex items-center space-x-2 bg-surface-base/80 p-2.5 rounded-xl border border-surface-border">
          <Sparkles className="w-4 h-4 text-brand-400 shrink-0 ml-1" />
          <span className="text-[11px] font-mono text-gray-400 shrink-0">Quick Presets:</span>
          <div className="flex items-center space-x-1.5 overflow-x-auto">
            <button
              type="button"
              onClick={() => loadPreset("api_ninjas")}
              className="text-[10px] font-mono px-2 py-1 rounded bg-brand-500/20 hover:bg-brand-500/30 text-brand-300 border border-brand-500/40 cursor-pointer transition-colors font-bold"
            >
              API Ninjas (Stock)
            </button>
            <button
              type="button"
              onClick={() => loadPreset("openweather")}
              className="text-[10px] font-mono px-2 py-1 rounded bg-surface-subtle hover:bg-surface-border text-gray-300 border border-surface-border cursor-pointer transition-colors"
            >
              OpenWeather (Key)
            </button>
            <button
              type="button"
              onClick={() => loadPreset("rig_telemetry")}
              className="text-[10px] font-mono px-2 py-1 rounded bg-surface-subtle hover:bg-surface-border text-gray-300 border border-surface-border cursor-pointer transition-colors"
            >
              Industrial Rig (Bearer)
            </button>
            <button
              type="button"
              onClick={() => loadPreset("open_meteo")}
              className="text-[10px] font-mono px-2 py-1 rounded bg-surface-subtle hover:bg-surface-border text-gray-300 border border-surface-border cursor-pointer transition-colors"
            >
              Open-Meteo (Public)
            </button>
          </div>
        </div>

        {/* Tab Selector */}
        <div className="flex border-b border-surface-border gap-1">
          <button
            type="button"
            onClick={() => setActiveTab("source")}
            className={`px-3 py-2 text-xs font-mono font-bold border-b-2 transition-colors cursor-pointer flex items-center space-x-1.5 ${
              activeTab === "source"
                ? "border-brand-500 text-brand-400"
                : "border-transparent text-gray-400 hover:text-gray-200"
            }`}
          >
            <Server className="w-3.5 h-3.5" />
            <span>1. Source Profile</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("auth")}
            className={`px-3 py-2 text-xs font-mono font-bold border-b-2 transition-colors cursor-pointer flex items-center space-x-1.5 ${
              activeTab === "auth"
                ? "border-brand-500 text-brand-400"
                : "border-transparent text-gray-400 hover:text-gray-200"
            }`}
          >
            <Key className="w-3.5 h-3.5" />
            <span>2. Security & Auth</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("endpoint")}
            className={`px-3 py-2 text-xs font-mono font-bold border-b-2 transition-colors cursor-pointer flex items-center space-x-1.5 ${
              activeTab === "endpoint"
                ? "border-brand-500 text-brand-400"
                : "border-transparent text-gray-400 hover:text-gray-200"
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            <span>3. Primary Endpoint</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("rule")}
            className={`px-3 py-2 text-xs font-mono font-bold border-b-2 transition-colors cursor-pointer flex items-center space-x-1.5 ${
              activeTab === "rule"
                ? "border-brand-500 text-brand-400"
                : "border-transparent text-gray-400 hover:text-gray-200"
            }`}
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            <span>4. Data Guard Rule</span>
          </button>
        </div>

        {/* Error Alert */}
        {error && (
          <div className="flex items-center space-x-2 p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-mono">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="flex flex-col space-y-4">
          {/* TAB 1: SOURCE PROFILE */}
          {activeTab === "source" && (
            <div className="flex flex-col space-y-3.5">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="sm:col-span-2 flex flex-col space-y-1.5">
                  <label className="text-[11px] font-mono font-bold uppercase text-gray-300">
                    Source Name *
                  </label>
                  <input
                    type="text"
                    value={sourceName}
                    onChange={(e) => setSourceName(e.target.value)}
                    placeholder="e.g. OpenWeatherMap Service"
                    className="tactile-concave rounded-xl px-3.5 py-2.5 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
                    required
                  />
                </div>

                <div className="flex flex-col space-y-1.5">
                  <label className="text-[11px] font-mono font-bold uppercase text-gray-300">
                    API Version
                  </label>
                  <input
                    type="text"
                    value={version}
                    onChange={(e) => setVersion(e.target.value)}
                    placeholder="v1"
                    className="tactile-concave rounded-xl px-3.5 py-2.5 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
                  />
                </div>
              </div>

              <div className="flex flex-col space-y-1.5">
                <label className="text-[11px] font-mono font-bold uppercase text-gray-300">
                  Base URL *
                </label>
                <input
                  type="text"
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder="https://api.example.com"
                  className="tactile-concave rounded-xl px-3.5 py-2.5 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
                  required
                />
              </div>

              <div className="flex flex-col space-y-1.5">
                <label className="text-[11px] font-mono font-bold uppercase text-gray-300">
                  Description
                </label>
                <textarea
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  rows={2}
                  placeholder="Operational scope and purpose of this upstream API source..."
                  className="tactile-concave rounded-xl px-3.5 py-2.5 text-xs font-sans text-white border border-surface-border focus:border-brand-500 outline-none resize-none"
                />
              </div>
            </div>
          )}

          {/* TAB 2: AUTH & SECURITY */}
          {activeTab === "auth" && (
            <div className="flex flex-col space-y-4">
              <label className="text-[11px] font-mono font-bold uppercase text-gray-300">
                Select Authentication Mode
              </label>

              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                <button
                  type="button"
                  onClick={() => setAuthType("none")}
                  className={`p-3 rounded-xl border flex flex-col items-center space-y-1.5 cursor-pointer transition-all ${
                    authType === "none"
                      ? "tactile-convex border-brand-500 text-brand-300"
                      : "tactile-concave border-surface-border text-gray-400 hover:text-white"
                  }`}
                >
                  <Globe className="w-5 h-5" />
                  <span className="text-[11px] font-mono font-bold">Public</span>
                </button>

                <button
                  type="button"
                  onClick={() => setAuthType("api_key")}
                  className={`p-3 rounded-xl border flex flex-col items-center space-y-1.5 cursor-pointer transition-all ${
                    authType === "api_key"
                      ? "tactile-convex border-emerald-500 text-emerald-400"
                      : "tactile-concave border-surface-border text-gray-400 hover:text-white"
                  }`}
                >
                  <Key className="w-5 h-5" />
                  <span className="text-[11px] font-mono font-bold">API Key</span>
                </button>

                <button
                  type="button"
                  onClick={() => setAuthType("bearer")}
                  className={`p-3 rounded-xl border flex flex-col items-center space-y-1.5 cursor-pointer transition-all ${
                    authType === "bearer"
                      ? "tactile-convex border-blue-500 text-blue-400"
                      : "tactile-concave border-surface-border text-gray-400 hover:text-white"
                  }`}
                >
                  <Lock className="w-5 h-5" />
                  <span className="text-[11px] font-mono font-bold">Bearer</span>
                </button>

                <button
                  type="button"
                  onClick={() => setAuthType("basic")}
                  className={`p-3 rounded-xl border flex flex-col items-center space-y-1.5 cursor-pointer transition-all ${
                    authType === "basic"
                      ? "tactile-convex border-amber-500 text-amber-400"
                      : "tactile-concave border-surface-border text-gray-400 hover:text-white"
                  }`}
                >
                  <ShieldCheck className="w-5 h-5" />
                  <span className="text-[11px] font-mono font-bold">Basic</span>
                </button>

                <button
                  type="button"
                  onClick={() => setAuthType("oauth2")}
                  className={`p-3 rounded-xl border flex flex-col items-center space-y-1.5 cursor-pointer transition-all ${
                    authType === "oauth2"
                      ? "tactile-convex border-purple-500 text-purple-400"
                      : "tactile-concave border-surface-border text-gray-400 hover:text-white"
                  }`}
                >
                  <Layers className="w-5 h-5" />
                  <span className="text-[11px] font-mono font-bold">OAuth2</span>
                </button>
              </div>

              {authType === "api_key" && (
                <div className="tactile-concave p-4 rounded-xl border border-surface-border flex flex-col space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <div className="flex flex-col space-y-1.5">
                      <label className="text-[10px] font-mono uppercase text-gray-400">
                        Placement
                      </label>
                      <select
                        value={placement}
                        onChange={(e) => setPlacement(e.target.value as "header" | "query")}
                        className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none cursor-pointer"
                      >
                        <option value="header">HTTP Header</option>
                        <option value="query">URL Query Parameter</option>
                      </select>
                    </div>

                    <div className="flex flex-col space-y-1.5">
                      <label className="text-[10px] font-mono uppercase text-gray-400">
                        {placement === "header" ? "Header Name" : "Parameter Key"}
                      </label>
                      <input
                        type="text"
                        value={placement === "header" ? headerName : paramName}
                        onChange={(e) =>
                          placement === "header"
                            ? setHeaderName(e.target.value)
                            : setParamName(e.target.value)
                        }
                        placeholder={placement === "header" ? "X-API-Key" : "appid"}
                        className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border outline-none bg-surface-base"
                      />
                    </div>
                  </div>

                  <div className="flex flex-col space-y-1.5">
                    <label className="text-[10px] font-mono uppercase text-gray-400">
                      Secret API Key Value
                    </label>
                    <input
                      type="password"
                      value={secretKey}
                      onChange={(e) => setSecretKey(e.target.value)}
                      placeholder="Paste secret API key (e.g. sk-live-987...)"
                      className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border outline-none bg-surface-base"
                    />
                  </div>

                  <div className="flex flex-col space-y-1.5">
                    <label className="text-[10px] font-mono uppercase text-gray-400">
                      Environment Secret Reference Name
                    </label>
                    <input
                      type="text"
                      value={secretRef}
                      onChange={(e) => setSecretRef(e.target.value)}
                      placeholder="e.g. OPENWEATHER_API_KEY"
                      className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-brand-300 border border-surface-border outline-none bg-surface-base"
                    />
                  </div>
                </div>
              )}

              {authType === "bearer" && (
                <div className="tactile-concave p-4 rounded-xl border border-surface-border flex flex-col space-y-3">
                  <div className="flex flex-col space-y-1.5">
                    <label className="text-[10px] font-mono uppercase text-gray-400">
                      Bearer Token Secret Value
                    </label>
                    <input
                      type="password"
                      value={secretKey}
                      onChange={(e) => setSecretKey(e.target.value)}
                      placeholder="Paste Bearer JWT or API token..."
                      className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border outline-none bg-surface-base"
                    />
                  </div>

                  <div className="flex flex-col space-y-1.5">
                    <label className="text-[10px] font-mono uppercase text-gray-400">
                      Environment Secret Reference Name
                    </label>
                    <input
                      type="text"
                      value={secretRef}
                      onChange={(e) => setSecretRef(e.target.value)}
                      placeholder="e.g. RIG_SCADA_TOKEN"
                      className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-brand-300 border border-surface-border outline-none bg-surface-base"
                    />
                  </div>
                </div>
              )}

              {authType === "basic" && (
                <div className="tactile-concave p-4 rounded-xl border border-surface-border flex flex-col space-y-3">
                  <div className="flex flex-col space-y-1.5">
                    <label className="text-[10px] font-mono uppercase text-gray-400">
                      Username *
                    </label>
                    <input
                      type="text"
                      value={authUsername}
                      onChange={(e) => setAuthUsername(e.target.value)}
                      placeholder="e.g. svc_telemetry"
                      className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border outline-none bg-surface-base"
                    />
                  </div>

                  <div className="flex flex-col space-y-1.5">
                    <label className="text-[10px] font-mono uppercase text-gray-400">
                      Password (stored in .env, never in DB)
                    </label>
                    <input
                      type="password"
                      value={secretKey}
                      onChange={(e) => setSecretKey(e.target.value)}
                      placeholder="Enter Basic Auth password..."
                      className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border outline-none bg-surface-base"
                    />
                  </div>

                  <div className="flex flex-col space-y-1.5">
                    <label className="text-[10px] font-mono uppercase text-gray-400">
                      Environment Secret Reference Name
                    </label>
                    <input
                      type="text"
                      value={secretRef}
                      onChange={(e) => setSecretRef(e.target.value)}
                      placeholder="e.g. JIRA_BASIC_PASSWORD"
                      className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-brand-300 border border-surface-border outline-none bg-surface-base"
                    />
                  </div>
                </div>
              )}

              {authType === "oauth2" && (
                <div className="tactile-concave p-4 rounded-xl border border-surface-border flex flex-col space-y-3">
                  <div className="flex flex-col space-y-1.5">
                    <label className="text-[10px] font-mono uppercase text-gray-400">
                      Token URL (Client Credentials) *
                    </label>
                    <input
                      type="text"
                      value={oauthTokenUrl}
                      onChange={(e) => setOauthTokenUrl(e.target.value)}
                      placeholder="https://auth.example.com/oauth/token"
                      className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border outline-none bg-surface-base"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div className="flex flex-col space-y-1.5">
                      <label className="text-[10px] font-mono uppercase text-gray-400">
                        Client ID *
                      </label>
                      <input
                        type="text"
                        value={oauthClientId}
                        onChange={(e) => setOauthClientId(e.target.value)}
                        placeholder="client_abc123"
                        className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border outline-none bg-surface-base"
                      />
                    </div>

                    <div className="flex flex-col space-y-1.5">
                      <label className="text-[10px] font-mono uppercase text-gray-400">
                        Scope (Optional)
                      </label>
                      <input
                        type="text"
                        value={oauthScope}
                        onChange={(e) => setOauthScope(e.target.value)}
                        placeholder="read:metrics write:alerts"
                        className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border outline-none bg-surface-base"
                      />
                    </div>
                  </div>

                  <div className="flex flex-col space-y-1.5">
                    <label className="text-[10px] font-mono uppercase text-gray-400">
                      Client Secret (stored in .env, auto-refreshed)
                    </label>
                    <input
                      type="password"
                      value={secretKey}
                      onChange={(e) => setSecretKey(e.target.value)}
                      placeholder="Paste OAuth2 client_secret..."
                      className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border outline-none bg-surface-base"
                    />
                  </div>

                  <div className="flex flex-col space-y-1.5">
                    <label className="text-[10px] font-mono uppercase text-gray-400">
                      Environment Secret Reference Name
                    </label>
                    <input
                      type="text"
                      value={secretRef}
                      onChange={(e) => setSecretRef(e.target.value)}
                      placeholder="e.g. ERP_OAUTH_CLIENT_SECRET"
                      className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-brand-300 border border-surface-border outline-none bg-surface-base"
                    />
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 3: PRIMARY ENDPOINT */}
          {activeTab === "endpoint" && (
            <div className="flex flex-col space-y-3.5">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="sm:col-span-2 flex flex-col space-y-1.5">
                  <label className="text-[11px] font-mono font-bold uppercase text-gray-300">
                    Operation Key (Tool Identifier)
                  </label>
                  <input
                    type="text"
                    value={operationKey}
                    onChange={(e) => setOperationKey(e.target.value)}
                    placeholder="e.g. get_current_weather"
                    className="tactile-concave rounded-xl px-3.5 py-2 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
                  />
                </div>

                <div className="flex flex-col space-y-1.5">
                  <label className="text-[11px] font-mono font-bold uppercase text-gray-300">
                    HTTP Method
                  </label>
                  <select
                    value={httpMethod}
                    onChange={(e) => setHttpMethod(e.target.value)}
                    className="tactile-concave rounded-xl px-3 py-2 text-xs font-mono font-bold text-white border border-surface-border bg-surface-base outline-none cursor-pointer"
                  >
                    <option value="GET">GET</option>
                    <option value="POST">POST</option>
                    <option value="PUT">PUT</option>
                    <option value="DELETE">DELETE</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="flex flex-col space-y-1.5">
                  <label className="text-[11px] font-mono font-bold uppercase text-gray-300">
                    Endpoint Name
                  </label>
                  <input
                    type="text"
                    value={endpointName}
                    onChange={(e) => setEndpointName(e.target.value)}
                    placeholder="e.g. Current Weather Conditions"
                    className="tactile-concave rounded-xl px-3.5 py-2 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
                  />
                </div>

                <div className="flex flex-col space-y-1.5">
                  <label className="text-[11px] font-mono font-bold uppercase text-gray-300">
                    Endpoint Path
                  </label>
                  <input
                    type="text"
                    value={endpointPath}
                    onChange={(e) => setEndpointPath(e.target.value)}
                    placeholder="/data/2.5/weather"
                    className="tactile-concave rounded-xl px-3.5 py-2 text-xs font-mono text-white border border-surface-border focus:border-brand-500 outline-none"
                  />
                </div>
              </div>

              <div className="flex flex-col space-y-1.5">
                <label className="text-[11px] font-mono font-bold uppercase text-gray-300">
                  Tool Description (Crucial for Agent Reasoning)
                </label>
                <textarea
                  value={endpointDesc}
                  onChange={(e) => setEndpointDesc(e.target.value)}
                  rows={2}
                  placeholder="Explain when and how the AI agent should call this tool..."
                  className="tactile-concave rounded-xl px-3.5 py-2 text-xs font-sans text-white border border-surface-border focus:border-brand-500 outline-none resize-none"
                />
              </div>

              <div className="tactile-concave p-3 rounded-xl border border-surface-border flex flex-col space-y-2">
                <span className="text-[10px] font-mono uppercase text-gray-400 font-bold">
                  Primary Parameter (Query Param)
                </span>
                <div className="grid grid-cols-3 gap-2">
                  <input
                    type="text"
                    value={param1Name}
                    onChange={(e) => setParam1Name(e.target.value)}
                    placeholder="Param name (e.g. q or city)"
                    className="tactile-convex rounded-lg px-2.5 py-1.5 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none"
                  />
                  <select
                    value={param1Type}
                    onChange={(e) => setParam1Type(e.target.value as "string" | "number")}
                    className="tactile-convex rounded-lg px-2.5 py-1.5 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none cursor-pointer"
                  >
                    <option value="string">string</option>
                    <option value="number">number</option>
                  </select>
                  <label className="flex items-center space-x-2 text-xs font-mono text-gray-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={param1Required}
                      onChange={(e) => setParam1Required(e.target.checked)}
                      className="rounded accent-brand-500 cursor-pointer"
                    />
                    <span>Required</span>
                  </label>
                </div>
              </div>
            </div>
          )}

          {/* TAB 4: SAFETY & GOVERNANCE RULE */}
          {activeTab === "rule" && (
            <div className="flex flex-col space-y-3.5">
              <label className="flex items-center space-x-2.5 p-3 rounded-xl tactile-concave border border-surface-border cursor-pointer">
                <input
                  type="checkbox"
                  checked={enableRule}
                  onChange={(e) => setEnableRule(e.target.checked)}
                  className="rounded w-4 h-4 accent-brand-500 cursor-pointer"
                />
                <div>
                  <p className="text-xs font-mono font-bold text-white">
                    Attach Declarative Safety Rule
                  </p>
                  <p className="text-[11px] font-mono text-gray-400">
                    Enforce real-time validation via Data Guard node whenever this API returns telemetry.
                  </p>
                </div>
              </label>

              {enableRule && (
                <div className="tactile-concave p-4 rounded-xl border border-surface-border flex flex-col space-y-3">
                  <div className="grid grid-cols-3 gap-3">
                    <div className="flex flex-col space-y-1.5">
                      <label className="text-[10px] font-mono uppercase text-gray-400">
                        Metric Key
                      </label>
                      <input
                        type="text"
                        value={ruleMetricKey}
                        onChange={(e) => setRuleMetricKey(e.target.value)}
                        placeholder="e.g. pressure_psi"
                        className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none"
                      />
                    </div>

                    <div className="flex flex-col space-y-1.5">
                      <label className="text-[10px] font-mono uppercase text-gray-400">
                        Operator
                      </label>
                      <select
                        value={ruleOperator}
                        onChange={(e) => setRuleOperator(e.target.value)}
                        className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none cursor-pointer"
                      >
                        <option value=">">&gt; (Greater than)</option>
                        <option value="<">&lt; (Less than)</option>
                        <option value=">=">&gt;= (Greater or equal)</option>
                        <option value="<=">&lt;= (Less or equal)</option>
                        <option value="==">== (Equal)</option>
                        <option value="!=">!= (Not equal)</option>
                      </select>
                    </div>

                    <div className="flex flex-col space-y-1.5">
                      <label className="text-[10px] font-mono uppercase text-gray-400">
                        Threshold
                      </label>
                      <input
                        type="text"
                        value={ruleThreshold}
                        onChange={(e) => setRuleThreshold(e.target.value)}
                        placeholder="4000"
                        className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div className="flex flex-col space-y-1.5">
                      <label className="text-[10px] font-mono uppercase text-gray-400">
                        Severity Level
                      </label>
                      <select
                        value={ruleSeverity}
                        onChange={(e) => setRuleSeverity(e.target.value as "WARNING" | "CRITICAL")}
                        className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none cursor-pointer"
                      >
                        <option value="CRITICAL">CRITICAL (Halt & Flag)</option>
                        <option value="WARNING">WARNING (Alert Only)</option>
                      </select>
                    </div>

                    <div className="flex flex-col space-y-1.5">
                      <label className="text-[10px] font-mono uppercase text-gray-400">
                        Violation Alert Message
                      </label>
                      <input
                        type="text"
                        value={ruleMessage}
                        onChange={(e) => setRuleMessage(e.target.value)}
                        placeholder="Alert message to surface in dashboard..."
                        className="tactile-convex rounded-lg px-2.5 py-2 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none"
                      />
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Footer Actions */}
          <div className="flex items-center justify-between pt-3 border-t border-surface-border">
            <div className="text-[10px] font-mono text-gray-500">
              Credentials are securely hashed and stored in Environment Secret Provider.
            </div>

            <div className="flex items-center space-x-2.5">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2 rounded-xl tactile-btn text-xs font-mono text-gray-400 hover:text-white cursor-pointer"
              >
                Cancel
              </button>

              <button
                type="submit"
                disabled={isSubmitting}
                className="px-5 py-2 rounded-xl tactile-btn bg-brand-500/20 text-brand-300 hover:text-brand-200 border border-brand-500/40 text-xs font-mono font-bold tracking-wider uppercase cursor-pointer flex items-center space-x-2 disabled:opacity-50"
              >
                {isSubmitting ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Deploying...</span>
                  </>
                ) : (
                  <>
                    <Plus className="w-3.5 h-3.5" />
                    <span>Register API Source</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};
