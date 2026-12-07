import React, { useState } from "react";
import { Cpu, Lock, Mail, User, Layers, ArrowRight, ShieldCheck, AlertCircle } from "lucide-react";
import { AuthUser, setAuthSession } from "../../api/authStorage";
import { loginUser, registerUser } from "../../api/client";

interface LoginScreenProps {
  onAuthenticated: (user: AuthUser) => void;
}

export const LoginScreen: React.FC<LoginScreenProps> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsSubmitting(true);

    try {
      if (mode === "login") {
        const res = await loginUser({ email: email.trim(), password });
        setAuthSession(res.access_token, res.user);
        onAuthenticated(res.user);
      } else {
        const res = await registerUser({
          email: email.trim(),
          password,
          full_name: fullName.trim(),
          workspace_name: workspaceName.trim() || undefined,
        });
        setAuthSession(res.access_token, res.user);
        onAuthenticated(res.user);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const fillDemoAdmin = () => {
    setMode("login");
    setEmail("admin@platform.local");
    setPassword("admin123");
    setError(null);
  };

  return (
    <div className="min-h-screen bg-surface-base text-gray-100 flex items-center justify-center p-6 font-sans">
      <div className="w-full max-w-md tactile-convex rounded-2xl border border-surface-border p-8 space-y-6">
        {/* Brand Header */}
        <div className="flex flex-col items-center text-center space-y-3">
          <div className="w-12 h-12 rounded-xl tactile-convex flex items-center justify-center text-brand-500 border border-brand-500/30">
            <Cpu className="w-6 h-6" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white tracking-wider uppercase font-mono">
              Agentic AI Platform
            </h1>
            <p className="text-xs text-gray-400 font-mono mt-1">
              Multi-Tenant Isolated Workspace Gateway
            </p>
          </div>
        </div>

        {/* Mode Switcher */}
        <div className="grid grid-cols-2 gap-2 p-1 rounded-xl tactile-concave border border-surface-border font-mono text-xs">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError(null);
            }}
            className={`py-2 rounded-lg transition-all cursor-pointer ${
              mode === "login"
                ? "bg-brand-600/25 text-brand-300 border border-brand-500/40 font-bold"
                : "text-gray-400 hover:text-gray-200"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setError(null);
            }}
            className={`py-2 rounded-lg transition-all cursor-pointer ${
              mode === "register"
                ? "bg-brand-600/25 text-brand-300 border border-brand-500/40 font-bold"
                : "text-gray-400 hover:text-gray-200"
            }`}
          >
            Create Account
          </button>
        </div>

        {error && (
          <div className="p-3 rounded-lg bg-red-950/40 border border-red-500/40 text-red-300 text-xs font-mono flex items-start space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-red-400" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4 font-mono">
          {mode === "register" && (
            <div>
              <label className="block text-[11px] text-gray-400 uppercase tracking-wider mb-1.5">
                Full Name
              </label>
              <div className="relative">
                <User className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Alex Rivera"
                  className="w-full tactile-concave rounded-lg border border-surface-border pl-10 pr-3 py-2.5 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>
            </div>
          )}

          <div>
            <label className="block text-[11px] text-gray-400 uppercase tracking-wider mb-1.5">
              Email Address
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@organization.local"
                className="w-full tactile-concave rounded-lg border border-surface-border pl-10 pr-3 py-2.5 text-xs text-white focus:outline-none focus:border-brand-500"
              />
            </div>
          </div>

          <div>
            <label className="block text-[11px] text-gray-400 uppercase tracking-wider mb-1.5">
              Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="password"
                required
                minLength={mode === "register" ? 4 : 1}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                className="w-full tactile-concave rounded-lg border border-surface-border pl-10 pr-3 py-2.5 text-xs text-white focus:outline-none focus:border-brand-500"
              />
            </div>
          </div>

          {mode === "register" && (
            <div>
              <label className="block text-[11px] text-gray-400 uppercase tracking-wider mb-1.5">
                Initial Workspace Name (Optional)
              </label>
              <div className="relative">
                <Layers className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={workspaceName}
                  onChange={(e) => setWorkspaceName(e.target.value)}
                  placeholder="e.g. Production Telemetry Ops"
                  className="w-full tactile-concave rounded-lg border border-surface-border pl-10 pr-3 py-2.5 text-xs text-white focus:outline-none focus:border-brand-500"
                />
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full py-2.5 px-4 rounded-xl bg-brand-600 hover:bg-brand-500 text-white text-xs font-bold uppercase tracking-wider flex items-center justify-center space-x-2 transition-all cursor-pointer disabled:opacity-50"
          >
            <span>
              {isSubmitting
                ? "Authenticating..."
                : mode === "login"
                ? "Sign In to Deck"
                : "Register & Provision Workspace"}
            </span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </form>

        {/* Demo Account Shortcut */}
        <div className="pt-4 border-t border-surface-border/70 flex items-center justify-between text-[11px] font-mono text-gray-400">
          <div className="flex items-center space-x-1.5">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
            <span>Demo Admin: admin@platform.local</span>
          </div>
          <button
            type="button"
            onClick={fillDemoAdmin}
            className="text-brand-400 hover:text-brand-300 underline cursor-pointer"
          >
            Auto-fill
          </button>
        </div>
      </div>
    </div>
  );
};
