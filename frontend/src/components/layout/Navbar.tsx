import React from "react";
import { Terminal, Layers, ShieldCheck, Activity } from "lucide-react";

export type TabType = "operation" | "registry" | "audit";

interface NavbarProps {
  activeTab: TabType;
  onSelectTab: (tab: TabType) => void;
  activeEndpointCount: number;
  activeRuleCount: number;
}

export const Navbar: React.FC<NavbarProps> = ({
  activeTab,
  onSelectTab,
  activeEndpointCount,
  activeRuleCount,
}) => {
  const tabs: { id: TabType; label: string; icon: React.FC<{ className?: string }>; badge?: number }[] = [
    {
      id: "operation",
      label: "Mission Operations",
      icon: Terminal,
    },
    {
      id: "registry",
      label: "API Registry & Tools",
      icon: Layers,
      badge: activeEndpointCount,
    },
    {
      id: "audit",
      label: "Safety & Governance",
      icon: ShieldCheck,
      badge: activeRuleCount,
    },
  ];

  return (
    <div className="w-full bg-surface-base px-6 pt-4 pb-2 border-b border-surface-border flex items-center justify-between">
      <div className="flex items-center space-x-3">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.id;

          return (
            <button
              key={tab.id}
              onClick={() => onSelectTab(tab.id)}
              className={`flex items-center space-x-2.5 px-4 py-2 rounded-lg text-xs font-mono font-medium border transition-all cursor-pointer ${
                isActive
                  ? "tactile-btn-active text-brand-400 border-brand-500/40 shadow-inner"
                  : "tactile-btn text-gray-400 hover:text-gray-200 border-surface-border"
              }`}
            >
              <Icon className={`w-4 h-4 ${isActive ? "text-brand-400" : "text-gray-400"}`} />
              <span>{tab.label}</span>
              {typeof tab.badge === "number" && tab.badge > 0 && (
                <span
                  className={`text-[10px] px-1.5 py-0.2 rounded-full font-mono ${
                    isActive
                      ? "bg-brand-500/20 text-brand-300 border border-brand-500/30"
                      : "bg-surface-base text-gray-400 border border-surface-border"
                  }`}
                >
                  {tab.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div className="flex items-center space-x-2 text-xs font-mono text-gray-500">
        <Activity className="w-3.5 h-3.5 text-brand-500 animate-pulse" />
        <span>REACTIVE GRAPH AGENT</span>
      </div>
    </div>
  );
};
