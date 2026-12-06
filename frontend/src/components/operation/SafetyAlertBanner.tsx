import React from "react";
import { AlertTriangle, ShieldAlert, ShieldCheck, X } from "lucide-react";
import { SafetyAlert } from "../../types/rules";

interface SafetyAlertBannerProps {
  alerts: SafetyAlert[];
  hasCriticalViolation: boolean;
  onDismiss?: () => void;
}

export const SafetyAlertBanner: React.FC<SafetyAlertBannerProps> = ({
  alerts,
  hasCriticalViolation,
  onDismiss,
}) => {
  if (alerts.length === 0 && !hasCriticalViolation) {
    return (
      <div className="tactile-convex-sm px-4 py-2.5 rounded-lg border border-surface-border flex items-center justify-between text-xs font-mono text-gray-400">
        <div className="flex items-center space-x-2">
          <ShieldCheck className="w-4 h-4 text-emerald-400" />
          <span>Data Governance Status: <strong className="text-emerald-400 font-semibold">ALL POLICIES NOMINAL</strong></span>
        </div>
        <span className="text-[11px] text-gray-500">Autonomous Data Guard Active</span>
      </div>
    );
  }

  const isCritical = hasCriticalViolation || alerts.some((a) => a.severity === "CRITICAL");

  return (
    <div
      className={`p-4 rounded-xl border flex flex-col space-y-3 transition-all ${
        isCritical
          ? "bg-red-950/40 border-red-500/50 glow-red"
          : "bg-amber-950/40 border-amber-500/50 glow-amber"
      }`}
    >
      {/* Banner Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center space-x-3">
          <div
            className={`w-8 h-8 rounded-lg flex items-center justify-center ${
              isCritical ? "bg-red-500/20 text-red-400" : "bg-amber-500/20 text-amber-400"
            }`}
          >
            {isCritical ? (
              <ShieldAlert className="w-5 h-5 animate-pulse" />
            ) : (
              <AlertTriangle className="w-5 h-5" />
            )}
          </div>
          <div>
            <h4
              className={`text-xs font-bold font-mono uppercase tracking-wider ${
                isCritical ? "text-red-300" : "text-amber-300"
              }`}
            >
              {isCritical
                ? "CRITICAL SAFETY VIOLATION INTERCEPTED"
                : "TELEMETRY ADVISORY ALERTS DETECTED"}
            </h4>
            <p className="text-[11px] font-mono text-gray-300">
              {isCritical
                ? "Data Guard Node halted further execution due to critical boundary breach."
                : "Rule Engine flagged non-critical telemetry anomalies for supervisory review."}
            </p>
          </div>
        </div>

        <div className="flex items-center space-x-2">
          <span
            className={`text-[10px] font-mono px-2 py-0.5 rounded font-bold uppercase ${
              isCritical
                ? "bg-red-500/30 text-red-200 border border-red-500/40"
                : "bg-amber-500/30 text-amber-200 border border-amber-500/40"
            }`}
          >
            {isCritical ? "HALTED / BLOCKED" : "WARNING LEVEL"}
          </span>
          {onDismiss && (
            <button
              type="button"
              onClick={onDismiss}
              title="Clear Alerts"
              className="flex items-center space-x-1 px-2 py-1 rounded-md text-[10px] font-mono text-gray-300 hover:text-white bg-surface-base/70 hover:bg-surface-base border border-surface-border transition-colors cursor-pointer"
            >
              <X className="w-3 h-3" />
              <span>Clear</span>
            </button>
          )}
        </div>
      </div>

      {/* Triggered Alerts List */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-2 pt-1">
        {alerts.map((alert, idx) => (
          <div
            key={idx}
            className="p-2.5 rounded-lg bg-surface-base/80 border border-surface-border text-xs font-mono flex flex-col space-y-1"
          >
            <div className="flex items-center justify-between">
              <span className="text-gray-400 font-bold">{alert.rule_id}</span>
              <span
                className={`text-[10px] px-1.5 py-0.2 rounded font-bold ${
                  alert.severity === "CRITICAL"
                    ? "text-red-400 bg-red-500/10 border border-red-500/30"
                    : "text-amber-400 bg-amber-500/10 border border-amber-500/30"
                }`}
              >
                {alert.severity}
              </span>
            </div>
            <p className="text-white text-[11px]">{alert.message}</p>
            <div className="text-[10px] text-gray-500 flex items-center justify-between pt-0.5 border-t border-surface-border/50">
              <span>Metric: {alert.metric}</span>
              <span>Observed: {String(alert.observed_value)} | Limit: {String(alert.threshold)}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
