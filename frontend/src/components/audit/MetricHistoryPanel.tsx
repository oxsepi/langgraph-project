import React, { Suspense, useEffect, useMemo, useState, useCallback } from "react";
import { TrendingUp, RefreshCw } from "lucide-react";
import { MeasurementMetricSummary, MeasurementPoint } from "../../types/rules";
import { fetchWorkspaceMeasurementMetrics, fetchWorkspaceMeasurements } from "../../api/client";
import { ChartSpec } from "../../utils/chartParser";

const LazyChartBlock = React.lazy(() =>
  import("../operation/ChartBlock").then((m) => ({ default: m.ChartBlock }))
);

interface MetricHistoryPanelProps {
  workspaceId: string;
}

const TIMEFRAMES = [
  { label: "1H", hours: 1 },
  { label: "24H", hours: 24 },
  { label: "7D", hours: 168 },
] as const;

export const MetricHistoryPanel: React.FC<MetricHistoryPanelProps> = ({ workspaceId }) => {
  const [metrics, setMetrics] = useState<MeasurementMetricSummary[]>([]);
  const [selectedKey, setSelectedKey] = useState<string>("");
  const [hours, setHours] = useState<number>(24);
  const [points, setPoints] = useState<MeasurementPoint[]>([]);
  const [loading, setLoading] = useState(false);

  const loadMetrics = useCallback(async () => {
    if (!workspaceId) return;
    try {
      const data = await fetchWorkspaceMeasurementMetrics(workspaceId);
      setMetrics(data);
      if (data.length > 0) {
        const firstId = `${data[0].metric_key}::${data[0].entity_key}`;
        setSelectedKey((prev) =>
          prev && data.some((m) => `${m.metric_key}::${m.entity_key}` === prev) ? prev : firstId
        );
      } else {
        setSelectedKey("");
        setPoints([]);
      }
    } catch {
      setMetrics([]);
    }
  }, [workspaceId]);

  const loadSeries = useCallback(async () => {
    if (!workspaceId || !selectedKey) {
      setPoints([]);
      return;
    }
    const [metricKey, entityKey] = selectedKey.split("::");
    setLoading(true);
    try {
      const data = await fetchWorkspaceMeasurements(workspaceId, {
        metricKey,
        entityKey,
        hours,
      });
      setPoints(data);
    } catch {
      setPoints([]);
    } finally {
      setLoading(false);
    }
  }, [workspaceId, selectedKey, hours]);

  useEffect(() => {
    loadMetrics();
  }, [loadMetrics]);

  useEffect(() => {
    loadSeries();
  }, [loadSeries]);

  const activeMetric = useMemo(
    () => metrics.find((m) => `${m.metric_key}::${m.entity_key}` === selectedKey) || null,
    [metrics, selectedKey]
  );

  const chartSpec: ChartSpec | null = useMemo(() => {
    if (!activeMetric || points.length === 0) return null;
    const numericPoints = points
      .map((pt) => {
        const num = typeof pt.value === "number" ? pt.value : Number(pt.value);
        if (!Number.isFinite(num)) return null;
        const dt = new Date(pt.observed_at);
        const label =
          hours > 24
            ? dt.toLocaleDateString(undefined, { month: "short", day: "numeric", hour: "2-digit" })
            : dt.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
        return { time: label, value: num };
      })
      .filter((x): x is { time: string; value: number } => x !== null);

    if (numericPoints.length === 0) return null;

    return {
      type: "area",
      title: `${activeMetric.metric_name || activeMetric.metric_key} (${activeMetric.entity_key})`,
      unit: activeMetric.unit || undefined,
      xKey: "time",
      series: [
        {
          key: "value",
          label: activeMetric.unit || activeMetric.metric_key,
          color: "#38bdf8",
        },
      ],
      data: numericPoints,
    };
  }, [activeMetric, points, hours]);

  return (
    <div className="tactile-convex p-5 rounded-xl border border-surface-border flex flex-col space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-surface-border/60 pb-3">
        <div className="flex items-center space-x-2">
          <TrendingUp className="w-4 h-4 text-brand-400" />
          <h3 className="text-xs font-bold text-white uppercase tracking-wider font-mono">
            Historical Metric Trends (PostgreSQL Time-Series)
          </h3>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {metrics.length > 0 && (
            <select
              value={selectedKey}
              onChange={(e) => setSelectedKey(e.target.value)}
              className="tactile-concave rounded-lg px-2.5 py-1 text-xs font-mono text-white border border-surface-border bg-surface-base outline-none cursor-pointer"
            >
              {metrics.map((m) => {
                const k = `${m.metric_key}::${m.entity_key}`;
                return (
                  <option key={k} value={k}>
                    {m.metric_key} · {m.entity_key} ({m.point_count})
                  </option>
                );
              })}
            </select>
          )}

          <div className="flex items-center space-x-1">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf.label}
                type="button"
                onClick={() => setHours(tf.hours)}
                className={`px-2 py-1 rounded text-[10px] font-mono font-bold border transition-colors cursor-pointer ${
                  hours === tf.hours
                    ? "bg-brand-500/20 text-brand-300 border-brand-500/40"
                    : "bg-surface-card text-gray-400 border-surface-border hover:text-white"
                }`}
              >
                {tf.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => {
              loadMetrics();
              loadSeries();
            }}
            disabled={loading}
            className="tactile-btn p-1.5 rounded-lg border border-surface-border text-gray-400 hover:text-white cursor-pointer"
            title="Refresh time-series"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {chartSpec ? (
        <Suspense
          fallback={
            <div className="h-64 rounded-xl border border-surface-border bg-surface-base/60 flex items-center justify-center text-xs font-mono text-gray-500 animate-pulse">
              Loading historical chart...
            </div>
          }
        >
          <LazyChartBlock spec={chartSpec} />
        </Suspense>
      ) : (
        <div className="tactile-concave p-6 rounded-xl border border-surface-border text-center text-xs font-mono text-gray-500">
          {metrics.length === 0
            ? "No historical measurements recorded yet. Run an agent query or enable scheduled monitoring on a rule to start accumulating time-series data."
            : "No numeric points found in the selected time window."}
        </div>
      )}
    </div>
  );
};
