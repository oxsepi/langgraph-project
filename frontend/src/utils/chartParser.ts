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

export type RuleOperator = ">" | ">=" | "<" | "<=" | "==" | "!=" | "between";
export type RuleSeverity = "INFO" | "WARNING" | "CRITICAL";

export interface RuleProposalSpec {
  endpoint_operation_key?: string;
  name?: string;
  source_path: string;
  operator: RuleOperator;
  threshold: number | [number, number];
  severity: RuleSeverity;
  message: string;
  unit?: string;
  monitor_enabled: boolean;
  monitor_interval_seconds: number;
  monitor_parameters: Record<string, unknown>;
}

export type ResponseSegment =
  | { kind: "text"; text: string }
  | { kind: "chart"; spec: ChartSpec }
  | { kind: "rule_proposal"; proposal: RuleProposalSpec };

export const CHART_PALETTE = [
  "#38bdf8",
  "#34d399",
  "#a78bfa",
  "#fbbf24",
  "#fb7185",
  "#22d3ee",
];

const STRUCTURED_BLOCK_RE = /```(chart-spec|rule-proposal)\s*([\s\S]*?)```/gi;

const VALID_OPERATORS = new Set<RuleOperator>([">", ">=", "<", "<=", "==", "!=", "between"]);
const VALID_SEVERITIES = new Set<RuleSeverity>(["INFO", "WARNING", "CRITICAL"]);

export function normalizeRuleProposal(raw: unknown): RuleProposalSpec | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const obj = raw as Record<string, unknown>;

  const sourcePath = String(obj.source_path ?? obj.field ?? obj.metric ?? "").trim();
  if (!sourcePath) return null;

  const rawOp = String(obj.operator ?? ">").trim() as RuleOperator;
  const operator: RuleOperator = VALID_OPERATORS.has(rawOp) ? rawOp : ">";

  let threshold: number | [number, number];
  if (operator === "between" && Array.isArray(obj.threshold) && obj.threshold.length === 2) {
    const lo = toNumeric(obj.threshold[0]);
    const hi = toNumeric(obj.threshold[1]);
    if (lo === null || hi === null) return null;
    threshold = [lo, hi];
  } else {
    const n = toNumeric(obj.threshold);
    if (n === null) return null;
    threshold = n;
  }

  const rawSev = String(obj.severity ?? "WARNING").trim().toUpperCase() as RuleSeverity;
  const severity: RuleSeverity = VALID_SEVERITIES.has(rawSev) ? rawSev : "WARNING";

  const rawInterval = toNumeric(obj.monitor_interval_seconds);
  const monitorInterval = rawInterval !== null ? Math.max(10, Math.round(rawInterval)) : 30;
  const monitorEnabled = obj.monitor_enabled === undefined ? true : Boolean(obj.monitor_enabled);

  const monitorParams =
    obj.monitor_parameters &&
    typeof obj.monitor_parameters === "object" &&
    !Array.isArray(obj.monitor_parameters)
      ? (obj.monitor_parameters as Record<string, unknown>)
      : {};

  const message =
    typeof obj.message === "string" && obj.message.trim()
      ? obj.message.trim()
      : `Alert: ${sourcePath} ${operator} ${Array.isArray(threshold) ? threshold.join("..") : threshold}`;

  return {
    endpoint_operation_key:
      typeof obj.endpoint_operation_key === "string" && obj.endpoint_operation_key.trim()
        ? obj.endpoint_operation_key.trim()
        : undefined,
    name: typeof obj.name === "string" && obj.name.trim() ? obj.name.trim() : undefined,
    source_path: sourcePath,
    operator,
    threshold,
    severity,
    message,
    unit: typeof obj.unit === "string" && obj.unit.trim() ? obj.unit.trim() : undefined,
    monitor_enabled: monitorEnabled,
    monitor_interval_seconds: monitorInterval,
    monitor_parameters: monitorParams,
  };
}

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

  STRUCTURED_BLOCK_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = STRUCTURED_BLOCK_RE.exec(content)) !== null) {
    const before = content.slice(lastIndex, match.index).trim();
    if (before) {
      segments.push({ kind: "text", text: before });
    }

    const blockKind = (match[1] || "").toLowerCase();
    const rawJson = (match[2] || "").trim();
    let parsed: unknown = null;
    try {
      parsed = JSON.parse(rawJson);
    } catch {
      parsed = null;
    }

    if (blockKind === "chart-spec") {
      const parsedSpec = parsed ? normalizeChartSpec(parsed) : null;
      if (parsedSpec) {
        segments.push({ kind: "chart", spec: parsedSpec });
      } else if (match[0].trim()) {
        segments.push({ kind: "text", text: match[0].trim() });
      }
    } else if (blockKind === "rule-proposal") {
      const proposal = parsed ? normalizeRuleProposal(parsed) : null;
      if (proposal) {
        segments.push({ kind: "rule_proposal", proposal });
      } else if (match[0].trim()) {
        segments.push({ kind: "text", text: match[0].trim() });
      }
    }

    lastIndex = match.index + match[0].length;
  }

  const tail = content.slice(lastIndex).trim();
  if (tail) {
    segments.push({ kind: "text", text: tail });
  }

  return segments.length > 0 ? segments : [{ kind: "text", text: content }];
}
