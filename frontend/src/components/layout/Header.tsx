import React from "react";
import { Cpu, Database, Server, RefreshCw, Layers, Plus, LogOut, User, Users } from "lucide-react";
import { HealthStatus, WorkspaceItem } from "../../types/workspace";
import { AuthUser } from "../../api/authStorage";

interface HeaderProps {
  health: HealthStatus | null;
  workspaces: WorkspaceItem[];
  selectedWorkspaceId: string;
  onSelectWorkspace: (id: string) => void;
  onOpenCreateWorkspace: () => void;
  onOpenUsersAdmin: () => void;
  onRefreshHealth: () => void;
  isRefreshingHealth: boolean;
  currentUser: AuthUser;
  onLogout: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  health,
  workspaces,
  selectedWorkspaceId,
  onSelectWorkspace,
  onOpenCreateWorkspace,
  onOpenUsersAdmin,
  onRefreshHealth,
  isRefreshingHealth,
  currentUser,
  onLogout,
}) => {
  const isHealthy = health?.status === "healthy";
  const isDbConnected = health?.database_connected ?? false;
  const localModelStatus = health?.details?.local_model === "online";
  const modelName = health?.details?.model_name || "Qwen2.5-Coder";

  return (
    <header className="h-18 border-b border-surface-border px-6 flex items-center justify-between bg-surface-base/80 backdrop-blur-md sticky top-0 z-30">
      {/* Brand & Platform Identity */}
      <div className="flex items-center space-x-4">
        <div className="w-10 h-10 rounded-xl tactile-convex flex items-center justify-center text-brand-500 border border-brand-500/20">
          <Cpu className="w-5 h-5" />
        </div>
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-sm font-bold text-white tracking-wider uppercase font-mono">
              Agentic AI
            </h1>
            <span className="text-xs px-2 py-0.5 rounded-full bg-brand-500/10 text-brand-400 border border-brand-500/30 font-mono">
              v{health?.version || "0.1.0"}
            </span>
          </div>
          <p className="text-xs text-gray-400 font-mono">
            Autonomous Multi-Source Operation Deck
          </p>
        </div>
      </div>

      {/* Center: Workspace Selector with Inset Tactile Look */}
      <div className="flex items-center space-x-3">
        <div className="flex items-center space-x-2 text-xs text-gray-400">
          <Layers className="w-4 h-4 text-gray-500" />
          <span className="font-mono">Workspace:</span>
        </div>
        <div className="relative">
          <select
            value={selectedWorkspaceId}
            onChange={(e) => onSelectWorkspace(e.target.value)}
            className="tactile-concave text-xs text-gray-100 py-2 px-3 pr-8 rounded-lg border border-surface-border focus:outline-none focus:border-brand-500 font-mono cursor-pointer appearance-none min-w-[220px]"
          >
            {workspaces.length === 0 ? (
              <option value="">No workspaces available</option>
            ) : (
              workspaces.map((ws) => (
                <option key={ws.id} value={ws.id} className="bg-surface-card text-gray-200">
                  {ws.name} ({ws.slug})
                </option>
              ))
            )}
          </select>
          <div className="pointer-events-none absolute inset-y-0 right-0 flex items-center px-2 text-gray-400">
            <svg className="w-4 h-4 fill-current" viewBox="0 0 20 20">
              <path d="M5.293 7.293a1 1 0 011.414 0L10 10.586l3.293-3.293a1 1 0 111.414 1.414l-4 4a1 1 0 01-1.414 0l-4-4a1 1 0 010-1.414z" />
            </svg>
          </div>
        </div>
        {currentUser.is_platform_admin && (
          <button
            type="button"
            onClick={onOpenCreateWorkspace}
            title="Create a new isolated workspace (Admin)"
            className="tactile-btn px-2.5 py-2 rounded-lg border border-surface-border text-xs font-mono text-brand-400 hover:text-brand-300 flex items-center space-x-1 cursor-pointer transition-all"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>New</span>
          </button>
        )}
      </div>

      {/* Right: Telemetry & Connection Indicators */}
      <div className="flex items-center space-x-3 text-xs font-mono">
        {/* Backend Status */}
        <div className="tactile-convex-sm px-3 py-1.5 rounded-lg border border-surface-border flex items-center space-x-2">
          <Server className="w-3.5 h-3.5 text-gray-400" />
          <span className="text-gray-300">FastAPI</span>
          <span
            className={`w-2 h-2 rounded-full ${
              isHealthy ? "bg-emerald-500 glow-emerald" : "bg-red-500 glow-red"
            }`}
          />
        </div>

        {/* PostgreSQL Status */}
        <div className="tactile-convex-sm px-3 py-1.5 rounded-lg border border-surface-border flex items-center space-x-2">
          <Database className="w-3.5 h-3.5 text-gray-400" />
          <span className="text-gray-300">PostgreSQL</span>
          <span
            className={`w-2 h-2 rounded-full ${
              isDbConnected ? "bg-emerald-500 glow-emerald" : "bg-red-500 glow-red"
            }`}
          />
        </div>

        {/* Local LLM Status */}
        <div className="tactile-convex-sm px-3 py-1.5 rounded-lg border border-surface-border flex items-center space-x-2">
          <Cpu className="w-3.5 h-3.5 text-gray-400" />
          <span className="text-gray-300 truncate max-w-[100px]" title={String(modelName)}>
            {String(modelName).split("-")[0]}
          </span>
          <span
            className={`w-2 h-2 rounded-full ${
              localModelStatus ? "bg-emerald-500 glow-emerald" : "bg-amber-500 glow-amber"
            }`}
            title={localModelStatus ? "LM Studio Online" : "LM Studio Offline"}
          />
        </div>

        {/* Refresh Button */}
        <button
          onClick={onRefreshHealth}
          disabled={isRefreshingHealth}
          title="Refresh telemetry"
          className="tactile-btn p-2 rounded-lg border border-surface-border text-gray-400 hover:text-white cursor-pointer transition-all disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isRefreshingHealth ? "animate-spin text-brand-400" : ""}`} />
        </button>

        {/* Admin Users Management Button */}
        {currentUser.is_platform_admin && (
          <button
            type="button"
            onClick={onOpenUsersAdmin}
            title="Manage platform users & admins"
            className="tactile-btn px-2.5 py-1.5 rounded-lg border border-brand-500/30 text-brand-300 hover:text-white flex items-center space-x-1.5 cursor-pointer transition-all"
          >
            <Users className="w-3.5 h-3.5" />
            <span>Users</span>
          </button>
        )}

        {/* User Badge & Logout */}
        <div
          className="tactile-convex-sm px-2.5 py-1.5 rounded-lg border border-surface-border flex items-center space-x-2"
          title={`${currentUser.full_name} (${currentUser.email})`}
        >
          <User className="w-3.5 h-3.5 text-brand-400" />
          <span className="text-gray-200 truncate max-w-[110px]">{currentUser.full_name}</span>
        </div>
        <button
          type="button"
          onClick={onLogout}
          title="Sign out"
          className="tactile-btn p-2 rounded-lg border border-surface-border text-gray-400 hover:text-red-400 cursor-pointer transition-all"
        >
          <LogOut className="w-3.5 h-3.5" />
        </button>
      </div>
    </header>
  );
};
