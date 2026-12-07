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

export type ChartKind = "bar" | "line" | "area" | "pie";

export interface ChartSeriesSpec {
  key: string;
  label?: string;
  color?: string;
}

export interface ChartSpec {
  type: ChartKind;
  title?: string;
  unit?: string;
  xKey: string;
  series: ChartSeriesSpec[];
  data: Record<string, unknown>[];
}

export type ResponseSegment =
  | { kind: "text"; text: string }
  | { kind: "chart"; spec: ChartSpec };

const CHART_PALETTE = [
  "#38bdf8", // sky-400
  "#34d399", // emerald-400
  "#a78bfa", // violet-400
  "#fbbf24", // amber-400
  "#fb7185", // rose-400
  "#22d3ee", // cyan-400
];

const CHART_BLOCK_RE = /```chart-spec\s*([\s\S]*?)```/gi;

function toNumeric(val: unknown): number | null {
  if (typeof val === "number" && Number.isFinite(val)) return val;
  if (typeof val === "string") {
    const cleaned = val.replace(/[$,%\s,]/g, "");
    if (!cleaned) return null;
    const n = Number(cleaned);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

export function normalizeChartSpec(raw: unknown): ChartSpec | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const rawData = obj.data;
  if (!Array.isArray(rawData) || rawData.length === 0) return null;

  const validRows = rawData.filter(
    (item): item is Record<string, unknown> => Boolean(item) && typeof item === "object" && !Array.isArray(item)
  );
  if (validRows.length === 0) return null;

  const rawType = String(obj.type || "bar").toLowerCase();
  const type: ChartKind =
    rawType === "line" || rawType === "area" || rawType === "pie" ? rawType : "bar";

  // Determine xKey
  const sampleRow = validRows[0];
  const candidateXKey =
    typeof obj.xKey === "string" && obj.xKey.trim()
      ? obj.xKey.trim()
      : "label" in sampleRow
      ? "label"
      : "name" in sampleRow
      ? "name"
      : "x" in sampleRow
      ? "x"
      : Object.keys(sampleRow)[0];

  // Determine series
  let series: ChartSeriesSpec[] = [];
  if (Array.isArray(obj.series) && obj.series.length > 0) {
    series = obj.series
      .filter((s): s is Record<string, unknown> => Boolean(s) && typeof s === "object")
      .map((s, idx) => ({
        key: String(s.key || "value"),
        label: s.label ? String(s.label) : String(s.key || "value"),
        color: typeof s.color === "string" ? s.color : CHART_PALETTE[idx % CHART_PALETTE.length],
      }));
  } else {
    const numericKeys = Object.keys(sampleRow).filter(
      (k) => k !== candidateXKey && toNumeric(sampleRow[k]) !== null
    );
    if (numericKeys.length === 0) return null;
    series = numericKeys.map((k, idx) => ({
      key: k,
      label: k === "value" && typeof obj.unit === "string" && obj.unit ? obj.unit : k,
      color: CHART_PALETTE[idx % CHART_PALETTE.length],
    }));
  }

  // Coerce numeric strings on series keys so Recharts renders bars/lines cleanly
  const normalizedData = validRows.map((row) => {
    const copy: Record<string, unknown> = { ...row };
    for (const s of series) {
      const n = toNumeric(row[s.key]);
      if (n !== null) {
        copy[s.key] = n;
      }
    }
    return copy;
  });

  return {
    type,
    title: typeof obj.title === "string" ? obj.title : undefined,
    unit: typeof obj.unit === "string" ? obj.unit : undefined,
    xKey: candidateXKey,
    series,
    data: normalizedData,
  };
}

export function parseResponseSegments(content: string): ResponseSegment[] {
  if (!content) return [];
  const segments: ResponseSegment[] = [];
  let lastIndex = 0;

  CHART_BLOCK_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = CHART_BLOCK_RE.exec(content)) !== null) {
    const before = content.slice(lastIndex, match.index).trim();
    if (before) {
      segments.push({ kind: "text", text: before });
    }

    const rawJson = (match[1] || "").trim();
    let parsedSpec: ChartSpec | null = null;
    try {
      parsedSpec = normalizeChartSpec(JSON.parse(rawJson));
    } catch {
      parsedSpec = null;
    }

    if (parsedSpec) {
      segments.push({ kind: "chart", spec: parsedSpec });
    } else if (match[0].trim()) {
      segments.push({ kind: "text", text: match[0].trim() });
    }

    lastIndex = match.index + match[0].length;
  }

  const tail = content.slice(lastIndex).trim();
  if (tail) {
    segments.push({ kind: "text", text: tail });
  }

  return segments.length > 0 ? segments : [{ kind: "text", text: content }];
}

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
