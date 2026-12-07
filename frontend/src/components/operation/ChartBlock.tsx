import React, { useMemo, useState } from "react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  LineChart,
  Line,
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from "recharts";
import { BarChart3, TrendingUp, Activity, PieChart as PieChartIcon } from "lucide-react";
import { CHART_PALETTE, ChartKind, ChartSpec } from "../../utils/chartParser";

interface ChartBlockProps {
  spec: ChartSpec;
}

export const ChartBlock: React.FC<ChartBlockProps> = ({ spec }) => {
  const [chartType, setChartType] = useState<ChartKind>(spec.type);
  const primarySeries = spec.series[0];

  const pieData = useMemo(() => {
    if (!primarySeries) return [];
    return spec.data.map((row, idx) => ({
      name: String(row[spec.xKey] ?? `#${idx + 1}`),
      value: Number(row[primarySeries.key] ?? 0),
    }));
  }, [spec, primarySeries]);

  const formatTooltipValue = (val: unknown) => {
    const num = typeof val === "number" ? val : Number(val);
    const formatted = Number.isFinite(num)
      ? num.toLocaleString(undefined, { maximumFractionDigits: 4 })
      : String(val);
    return spec.unit ? `${formatted} ${spec.unit}` : formatted;
  };

  return (
    <div className="my-3 rounded-xl border border-surface-border bg-surface-base/80 p-4 flex flex-col space-y-3">
      {/* Chart Header & Interactive Type Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-surface-border/50 pb-2.5">
        <div className="flex items-center space-x-2">
          <BarChart3 className="w-4 h-4 text-brand-400" />
          <span className="text-xs font-mono font-bold text-white">
            {spec.title || "Telemetry Visualization"}
          </span>
          {spec.unit && (
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-brand-500/10 text-brand-300 border border-brand-500/30">
              {spec.unit}
            </span>
          )}
        </div>

        <div className="flex items-center space-x-1">
          {(
            [
              { id: "bar", label: "Bar", Icon: BarChart3 },
              { id: "line", label: "Line", Icon: TrendingUp },
              { id: "area", label: "Area", Icon: Activity },
              { id: "pie", label: "Pie", Icon: PieChartIcon },
            ] as const
          ).map(({ id, label, Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => setChartType(id)}
              className={`px-2 py-1 rounded text-[10px] font-mono flex items-center space-x-1 border transition-all cursor-pointer ${
                chartType === id
                  ? "bg-brand-500/20 text-brand-300 border-brand-500/40"
                  : "bg-surface-card text-gray-400 border-surface-border hover:text-white"
              }`}
            >
              <Icon className="w-3 h-3" />
              <span>{label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Responsive Chart Viewport */}
      <div className="w-full h-64">
        <ResponsiveContainer width="100%" height="100%">
          {chartType === "bar" ? (
            <BarChart data={spec.data} margin={{ top: 8, right: 16, left: 4, bottom: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey={spec.xKey} stroke="#94a3b8" tick={{ fontSize: 11, fill: "#94a3b8" }} />
              <YAxis stroke="#94a3b8" tick={{ fontSize: 11, fill: "#94a3b8" }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  borderRadius: "8px",
                  fontSize: "11px",
                  fontFamily: "monospace",
                }}
                formatter={(value: unknown) => formatTooltipValue(value)}
              />
              {spec.series.length > 1 && <Legend wrapperStyle={{ fontSize: "11px" }} />}
              {spec.series.map((s, idx) => (
                <Bar
                  key={s.key}
                  dataKey={s.key}
                  name={s.label || s.key}
                  fill={s.color || CHART_PALETTE[idx % CHART_PALETTE.length]}
                  radius={[6, 6, 0, 0]}
                />
              ))}
            </BarChart>
          ) : chartType === "line" ? (
            <LineChart data={spec.data} margin={{ top: 8, right: 16, left: 4, bottom: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey={spec.xKey} stroke="#94a3b8" tick={{ fontSize: 11, fill: "#94a3b8" }} />
              <YAxis stroke="#94a3b8" tick={{ fontSize: 11, fill: "#94a3b8" }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  borderRadius: "8px",
                  fontSize: "11px",
                  fontFamily: "monospace",
                }}
                formatter={(value: unknown) => formatTooltipValue(value)}
              />
              {spec.series.length > 1 && <Legend wrapperStyle={{ fontSize: "11px" }} />}
              {spec.series.map((s, idx) => (
                <Line
                  key={s.key}
                  type="monotone"
                  dataKey={s.key}
                  name={s.label || s.key}
                  stroke={s.color || CHART_PALETTE[idx % CHART_PALETTE.length]}
                  strokeWidth={2}
                  dot={{ r: 4 }}
                  activeDot={{ r: 6 }}
                />
              ))}
            </LineChart>
          ) : chartType === "area" ? (
            <AreaChart data={spec.data} margin={{ top: 8, right: 16, left: 4, bottom: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey={spec.xKey} stroke="#94a3b8" tick={{ fontSize: 11, fill: "#94a3b8" }} />
              <YAxis stroke="#94a3b8" tick={{ fontSize: 11, fill: "#94a3b8" }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  borderRadius: "8px",
                  fontSize: "11px",
                  fontFamily: "monospace",
                }}
                formatter={(value: unknown) => formatTooltipValue(value)}
              />
              {spec.series.length > 1 && <Legend wrapperStyle={{ fontSize: "11px" }} />}
              {spec.series.map((s, idx) => {
                const color = s.color || CHART_PALETTE[idx % CHART_PALETTE.length];
                return (
                  <Area
                    key={s.key}
                    type="monotone"
                    dataKey={s.key}
                    name={s.label || s.key}
                    stroke={color}
                    fill={color}
                    fillOpacity={0.2}
                    strokeWidth={2}
                  />
                );
              })}
            </AreaChart>
          ) : (
            <PieChart>
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  borderRadius: "8px",
                  fontSize: "11px",
                  fontFamily: "monospace",
                }}
                formatter={(value: unknown) => formatTooltipValue(value)}
              />
              <Legend wrapperStyle={{ fontSize: "11px" }} />
              <Pie
                data={pieData}
                dataKey="value"
                nameKey="name"
                cx="50%"
                cy="50%"
                outerRadius={82}
                label={({ name }) => String(name)}
              >
                {pieData.map((_, idx) => (
                  <Cell key={idx} fill={CHART_PALETTE[idx % CHART_PALETTE.length]} />
                ))}
              </Pie>
            </PieChart>
          )}
        </ResponsiveContainer>
      </div>
    </div>
  );
};
