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

export const CHART_PALETTE = [
  "#38bdf8",
  "#34d399",
  "#a78bfa",
  "#fbbf24",
  "#fb7185",
  "#22d3ee",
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
    (item): item is Record<string, unknown> =>
      Boolean(item) && typeof item === "object" && !Array.isArray(item)
  );
  if (validRows.length === 0) return null;

  const rawType = String(obj.type || "bar").toLowerCase();
  const type: ChartKind =
    rawType === "line" || rawType === "area" || rawType === "pie" ? rawType : "bar";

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
