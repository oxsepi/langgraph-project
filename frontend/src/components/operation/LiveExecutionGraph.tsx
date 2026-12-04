import React, { useState, useEffect, useCallback, useRef } from "react";
import {
  ReactFlow,
  Node,
  Edge,
  Background,
  Controls,
  useNodesState,
  useEdgesState,
  MarkerType,
  Handle,
  Position,
  NodeProps,
  BackgroundVariant,
  useReactFlow,
  ReactFlowProvider,
  Panel,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Brain,
  Wrench,
  CheckCircle2,
  AlertOctagon,
  ShieldAlert,
  ShieldCheck,
  Loader2,
  Clock,
  Terminal,
  ListTodo,
  Activity,
  Layers,
  Database,
  X,
} from "lucide-react";
import { ExecutionGraphNode } from "./InteractiveExecutionGraph";
import { PlanItem } from "../../types/agent";

// ── Layout constants ─────────────────────────────────────────────────────────
const COL_GAP = 250; // horizontal gap between columns
const ROW_H   = 112; // vertical gap between parallel nodes
const NODE_W  = 216; // node width

// ── Node color palette ───────────────────────────────────────────────────────
interface Palette { border: string; glow: string; icon: string }

const PALETTE: Record<string, Palette> = {
  start:       { border: "#3b82f6", glow: "#1d4ed8", icon: "#93c5fd" },
  context:     { border: "#06b6d4", glow: "#0e7490", icon: "#67e8f9" },
  agent:       { border: "#6366f1", glow: "#4338ca", icon: "#a5b4fc" },
  plan:        { border: "#a855f7", glow: "#7c3aed", icon: "#d8b4fe" },
  tool_call:   { border: "#f59e0b", glow: "#b45309", icon: "#fcd34d" },
  tool_result: { border: "#10b981", glow: "#047857", icon: "#6ee7b7" },
  guard:       { border: "#14b8a6", glow: "#0f766e", icon: "#5eead4" },
  ai_thought:  { border: "#6366f1", glow: "#4338ca", icon: "#a5b4fc" },
  completed:   { border: "#22c55e", glow: "#15803d", icon: "#86efac" },
  error:       { border: "#ef4444", glow: "#b91c1c", icon: "#fca5a5" },
};

// ── React Flow custom CSS overrides injected once ────────────────────────────
const RF_DARK_STYLES = `
  @keyframes rf-node-pulse {
    0%, 100% { box-shadow: 0 0 12px rgba(245, 158, 11, 0.35); }
    50%      { box-shadow: 0 0 24px rgba(245, 158, 11, 0.75); }
  }
  .rf-node-running {
    animation: rf-node-pulse 1.4s ease-in-out infinite;
  }
  .rf-dark .react-flow__controls {
    background: #0f172a !important;
    border: 1px solid #1e293b !important;
    border-radius: 8px !important;
    box-shadow: none !important;
  }
  .rf-dark .react-flow__controls-button {
    background: #0f172a !important;
    border-color: #1e293b !important;
    fill: #64748b !important;
    color: #64748b !important;
  }
  .rf-dark .react-flow__controls-button:hover {
    background: #1e293b !important;
    fill: #94a3b8 !important;
    color: #94a3b8 !important;
  }
  .rf-dark .react-flow__edge-path {
    stroke: #334155;
  }
  .rf-dark .react-flow__node {
    border: none !important;
    background: transparent !important;
    box-shadow: none !important;
    padding: 0 !important;
  }
`;

function injectStyles() {
  if (typeof document !== "undefined" && !document.getElementById("rf-dark-styles")) {
    const tag = document.createElement("style");
    tag.id = "rf-dark-styles";
    tag.textContent = RF_DARK_STYLES;
    document.head.appendChild(tag);
  }
}

function formatDuration(ms?: number): string | null {
  if (ms === undefined || ms === null) return null;
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

// ── Custom Node component ────────────────────────────────────────────────────
function ExecutionFlowNode({ data, selected }: NodeProps) {
  const step = data.step as ExecutionGraphNode;
  const isRunning = step.status === "running" || (!!data.isLatest && !!data.isStreaming && step.status !== "completed" && step.status !== "error");
  const isError = step.status === "error" || step.type === "error" || !!step.hasCriticalViolation;

  const basePal: Palette = isError
    ? PALETTE.error
    : (PALETTE[step.type] ?? PALETTE.start);

  const pal: Palette = isRunning
    ? { border: "#f59e0b", glow: "#b45309", icon: "#fcd34d" }
    : basePal;

  const durationText = formatDuration(step.durationMs);

  function NodeIcon() {
    if (isRunning) {
      return <Loader2 size={13} color={pal.icon} className="animate-spin" />;
    }
    const p = { size: 13, color: pal.icon };
    switch (step.type) {
      case "start":       return <Terminal {...p} />;
      case "context":     return <Database {...p} />;
      case "agent":       return <Brain {...p} />;
      case "plan":        return <ListTodo {...p} />;
      case "tool_call":   return <Wrench {...p} />;
      case "tool_result": return <Activity {...p} />;
      case "guard":       return isError ? <ShieldAlert {...p} /> : <ShieldCheck {...p} />;
      case "ai_thought":  return <Brain {...p} />;
      case "completed":   return <CheckCircle2 {...p} />;
      case "error":       return <AlertOctagon {...p} />;
      default:            return <Activity {...p} />;
    }
  }

  return (
    <div
      className={isRunning ? "rf-node-running" : undefined}
      style={{
        width:        NODE_W,
        background:   "#080f20",
        border:       `1.5px solid ${selected ? "#ffffff88" : pal.border}`,
        borderRadius: 10,
        padding:      "10px 13px",
        boxShadow:    isRunning ? undefined : `0 0 ${selected ? 22 : 12}px ${pal.glow}55`,
        cursor:       "pointer",
        fontFamily:   "ui-monospace, 'JetBrains Mono', monospace",
        userSelect:   "none",
        transition:   "box-shadow 0.25s, border-color 0.25s",
        position:     "relative",
      }}
    >
      <Handle
        type="target"
        position={Position.Left}
        style={{ background: pal.border, border: "none", width: 8, height: 8, borderRadius: "50%" }}
      />

      {/* Title row */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6, marginBottom: 3 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
          <NodeIcon />
          <span style={{
            color:         "#f1f5f9",
            fontSize:      9.5,
            fontWeight:    700,
            textTransform: "uppercase",
            letterSpacing: "0.06em",
            lineHeight:    1.3,
            overflow:      "hidden",
            textOverflow:  "ellipsis",
            whiteSpace:    "nowrap",
          }}>
            {step.title}
          </span>
        </div>
        {isRunning && (
          <span style={{
            fontSize: 7, color: "#fcd34d", fontWeight: 700,
            background: "#451a03", border: "1px solid #b45309",
            borderRadius: 4, padding: "1px 4px", flexShrink: 0,
          }}>
            LIVE
          </span>
        )}
      </div>

      {/* Tool name / Subtitle */}
      {(step.toolName || step.subtitle) && (
        <div style={{
          marginLeft: 19, color: pal.icon, fontSize: 8.5, opacity: 0.9,
          marginBottom: 2, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
        }}>
          {step.toolName || step.subtitle}
        </div>
      )}

      {/* Critical badge */}
      {step.hasCriticalViolation && (
        <div style={{
          marginTop: 4, fontSize: 7.5, color: "#fca5a5",
          fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.08em",
        }}>
          CRITICAL VIOLATION
        </div>
      )}

      {/* Footer: timestamp + duration */}
      <div style={{
        display: "flex", alignItems: "center", justifyContent: "space-between",
        color: "#475569", fontSize: 7.5, marginTop: 5,
      }}>
        <span>{step.timestamp}</span>
        {durationText && (
          <span style={{ color: "#64748b" }}>{durationText}</span>
        )}
      </div>

      <Handle
        type="source"
        position={Position.Right}
        style={{ background: pal.border, border: "none", width: 8, height: 8, borderRadius: "50%" }}
      />
    </div>
  );
}

const nodeTypes = { executionNode: ExecutionFlowNode };

// ── Dynamic layout builder: arranges all rounds cleanly with zero blank gaps ──
function buildLayout(
  steps: ExecutionGraphNode[],
  isStreaming: boolean,
): { nodes: Node[]; edges: Edge[] } {
  const nodes: Node[] = [];
  const edges: Edge[] = [];

  if (steps.length === 0) return { nodes, edges };

  const latestId = steps[steps.length - 1].id;

  // Determine vertical height based on max parallel tool fan-out across rounds
  let maxBatch = 1;
  let curBatch = 0;
  for (const s of steps) {
    if (s.type === "tool_call") {
      curBatch += 1;
      if (curBatch > maxBatch) maxBatch = curBatch;
    } else {
      curBatch = 0;
    }
  }
  const centerY = ((maxBatch - 1) * ROW_H) / 2;

  function pushNode(step: ExecutionGraphNode, colIdx: number, y: number) {
    const isLatest = step.id === latestId;
    nodes.push({
      id:       step.id,
      type:     "executionNode",
      position: { x: colIdx * COL_GAP, y },
      data:     { step, isLatest, isStreaming },
    });
  }

  function pushEdge(src: string, tgt: string, active: boolean) {
    edges.push({
      id:       `e-${src}-${tgt}`,
      source:   src,
      target:   tgt,
      type:     "smoothstep",
      animated: active,
      markerEnd: {
        type:   MarkerType.ArrowClosed,
        width:  13,
        height: 13,
        color:  active ? "#f59e0b" : "#334155",
      },
      style: { stroke: active ? "#f59e0b" : "#334155", strokeWidth: 1.5 },
    });
  }

  let col = 0;
  let prevLayerIds: string[] = [];
  let i = 0;

  while (i < steps.length) {
    const step = steps[i];

    // Group consecutive tool_call nodes in the same round as a vertical column
    if (step.type === "tool_call") {
      const toolCallBatch: ExecutionGraphNode[] = [];
      while (i < steps.length && steps[i].type === "tool_call") {
        toolCallBatch.push(steps[i]);
        i += 1;
      }

      const startY = centerY - ((toolCallBatch.length - 1) * ROW_H) / 2;
      const callIds: string[] = [];
      toolCallBatch.forEach((tc, idx) => {
        pushNode(tc, col, startY + idx * ROW_H);
        callIds.push(tc.id);
        prevLayerIds.forEach((pid) => {
          pushEdge(pid, tc.id, isStreaming && tc.status === "running");
        });
      });
      col += 1;

      // Consume matching consecutive tool_result nodes right beside tool_calls
      if (i < steps.length && steps[i].type === "tool_result") {
        const resultBatch: ExecutionGraphNode[] = [];
        while (i < steps.length && steps[i].type === "tool_result") {
          resultBatch.push(steps[i]);
          i += 1;
        }
        const resStartY = centerY - ((resultBatch.length - 1) * ROW_H) / 2;
        const resultIds: string[] = [];
        resultBatch.forEach((tr, idx) => {
          pushNode(tr, col, resStartY + idx * ROW_H);
          resultIds.push(tr.id);
          const matchingCall = toolCallBatch.find(
            (tc, cIdx) =>
              (tc.toolName && tc.toolName === tr.toolName && cIdx === idx) ||
              cIdx === idx
          ) ?? toolCallBatch[0];
          if (matchingCall) {
            pushEdge(matchingCall.id, tr.id, isStreaming && tr.id === latestId);
          }
        });
        prevLayerIds = resultIds;
        col += 1;
      } else {
        prevLayerIds = callIds;
      }
      continue;
    }

    // Group stray consecutive tool_result nodes if emitted out of batch
    if (step.type === "tool_result") {
      const resultBatch: ExecutionGraphNode[] = [];
      while (i < steps.length && steps[i].type === "tool_result") {
        resultBatch.push(steps[i]);
        i += 1;
      }
      const resStartY = centerY - ((resultBatch.length - 1) * ROW_H) / 2;
      const resultIds: string[] = [];
      resultBatch.forEach((tr, idx) => {
        pushNode(tr, col, resStartY + idx * ROW_H);
        resultIds.push(tr.id);
        prevLayerIds.forEach((pid) => {
          pushEdge(pid, tr.id, isStreaming && tr.id === latestId);
        });
      });
      prevLayerIds = resultIds;
      col += 1;
      continue;
    }

    // Single centered sequential node (start, context, agent, plan, guard, ai_thought, completed, error)
    pushNode(step, col, centerY);
    prevLayerIds.forEach((pid) => {
      pushEdge(pid, step.id, isStreaming && (step.status === "running" || step.id === latestId));
    });
    prevLayerIds = [step.id];
    col += 1;
    i += 1;
  }

  return { nodes, edges };
}

// ── Inner canvas (must live inside ReactFlowProvider) ────────────────────────
interface CanvasProps {
  steps:        ExecutionGraphNode[];
  isStreaming:  boolean;
  onNodeSelect: (step: ExecutionGraphNode | null) => void;
}

function GraphCanvas({ steps, isStreaming, onNodeSelect }: CanvasProps) {
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const { fitView } = useReactFlow();

  const prevNodeCountRef = useRef(0);

  useEffect(() => {
    const { nodes: n, edges: e } = buildLayout(steps, isStreaming);
    setNodes(n);
    setEdges(e);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [steps, isStreaming]);

  useEffect(() => {
    if (nodes.length > 0 && nodes.length !== prevNodeCountRef.current) {
      prevNodeCountRef.current = nodes.length;
      const timer = setTimeout(() => fitView({ padding: 0.22, duration: 280 }), 40);
      return () => clearTimeout(timer);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nodes.length]);

  const onNodeClick = useCallback((_: React.MouseEvent, node: Node) => {
    onNodeSelect(node.data.step as ExecutionGraphNode);
  }, [onNodeSelect]);

  const onPaneClick = useCallback(() => {
    onNodeSelect(null);
  }, [onNodeSelect]);

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      onNodeClick={onNodeClick}
      onPaneClick={onPaneClick}
      nodeTypes={nodeTypes}
      fitView
      fitViewOptions={{ padding: 0.22 }}
      minZoom={0.2}
      maxZoom={2.5}
      proOptions={{ hideAttribution: true }}
      className="rf-dark"
      style={{ background: "#020617" }}
    >
      <Background
        variant={BackgroundVariant.Dots}
        gap={24}
        size={1}
        color="#0f172a"
      />
      <Controls showInteractive={false} />
      <Panel position="bottom-right">
        <span style={{
          fontSize: 8.5, color: "#475569",
          fontFamily: "ui-monospace, monospace", userSelect: "none",
        }}>
          scroll to zoom · drag to pan · click node to inspect
        </span>
      </Panel>
    </ReactFlow>
  );
}

// ── Node inspector panel ─────────────────────────────────────────────────────
function NodeInspector({
  step,
  onClose,
}: {
  step: ExecutionGraphNode;
  onClose: () => void;
}) {
  const pal: Palette = PALETTE[step.type] ?? PALETTE.start;

  function renderJSON(val: unknown): string {
    if (val === null || val === undefined) return "—";
    if (typeof val === "object") return JSON.stringify(val, null, 2);
    return String(val);
  }

  const hasArgs   = step.args   && Object.keys(step.args).length > 0;
  const hasOutput = step.output !== undefined && step.output !== null;
  const hasDetail = !!step.detail && !hasArgs && !hasOutput;
  const hasPlan   = step.plan && step.plan.length > 0;
  const hasAlerts = step.alerts && step.alerts.length > 0;

  return (
    <div style={{
      borderTop:  "1px solid #0f172a",
      padding:    "12px 16px",
      background: "#020617",
      fontFamily: "ui-monospace, 'JetBrains Mono', monospace",
      overflowY:  "auto",
      maxHeight:  220,
    }}>
      <div style={{
        display:        "flex",
        alignItems:     "center",
        justifyContent: "space-between",
        marginBottom:   10,
      }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span style={{
            width: 7, height: 7, borderRadius: "50%",
            background: pal.border,
            boxShadow:  `0 0 6px ${pal.border}`,
            display:    "inline-block",
          }} />
          <span style={{
            color: "#f1f5f9", fontSize: 10, fontWeight: 700,
            textTransform: "uppercase", letterSpacing: "0.06em",
          }}>
            {step.title}
          </span>
          {step.toolName && (
            <span style={{ color: pal.icon, fontSize: 9, opacity: 0.85 }}>
              [{step.toolName}]
            </span>
          )}
          <span style={{ color: "#475569", fontSize: 8 }}>{step.timestamp}</span>
          {step.durationMs !== undefined && (
            <span style={{ color: "#64748b", fontSize: 8 }}>
              ({formatDuration(step.durationMs)})
            </span>
          )}
        </div>
        <button
          onClick={onClose}
          style={{
            background: "none", border: "none", cursor: "pointer",
            color: "#475569", padding: 2, lineHeight: 1,
          }}
        >
          <X size={12} />
        </button>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
        {hasArgs && (
          <div>
            <div style={{ color: "#64748b", fontSize: 7.5, fontWeight: 700, textTransform: "uppercase", marginBottom: 4 }}>
              Arguments
            </div>
            <pre style={{
              color: "#94a3b8", fontSize: 8, background: "#0a0f1e",
              border: "1px solid #1e293b", borderRadius: 6,
              padding: "6px 8px", margin: 0,
              overflowX: "auto", whiteSpace: "pre-wrap", wordBreak: "break-word",
            }}>
              {renderJSON(step.args)}
            </pre>
          </div>
        )}

        {hasOutput && (
          <div>
            <div style={{ color: "#64748b", fontSize: 7.5, fontWeight: 700, textTransform: "uppercase", marginBottom: 4 }}>
              Output
            </div>
            <pre style={{
              color: "#94a3b8", fontSize: 8, background: "#0a0f1e",
              border: "1px solid #1e293b", borderRadius: 6,
              padding: "6px 8px", margin: 0,
              overflowX: "auto", whiteSpace: "pre-wrap", wordBreak: "break-word",
            }}>
              {renderJSON(step.output)}
            </pre>
          </div>
        )}

        {hasDetail && (
          <div style={{ gridColumn: "1 / -1" }}>
            <div style={{ color: "#64748b", fontSize: 7.5, fontWeight: 700, textTransform: "uppercase", marginBottom: 4 }}>
              Detail
            </div>
            <pre style={{
              color: "#94a3b8", fontSize: 8, background: "#0a0f1e",
              border: "1px solid #1e293b", borderRadius: 6,
              padding: "6px 8px", margin: 0,
              overflowX: "auto", whiteSpace: "pre-wrap", wordBreak: "break-word",
            }}>
              {step.detail}
            </pre>
          </div>
        )}

        {hasPlan && (
          <div style={{ gridColumn: "1 / -1" }}>
            <div style={{ color: "#a855f7", fontSize: 7.5, fontWeight: 700, textTransform: "uppercase", marginBottom: 4 }}>
              Decomposed Sub-Tasks ({step.plan!.length})
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              {step.plan!.map((p) => (
                <div key={p.id} style={{
                  fontSize: 8, color: "#cbd5e1", background: "#0a0f1e",
                  border: "1px solid #1e293b", borderRadius: 4, padding: "4px 8px",
                  display: "flex", justifyContent: "space-between",
                }}>
                  <span>#{p.id} {p.tool}({JSON.stringify(p.args || {})})</span>
                  <span style={{ color: p.status === "completed" ? "#22c55e" : "#f59e0b" }}>
                    {p.status}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {hasAlerts && (
          <div style={{ gridColumn: "1 / -1" }}>
            <div style={{
              color: "#ef4444", fontSize: 7.5, fontWeight: 700,
              textTransform: "uppercase", marginBottom: 4,
            }}>
              Safety Alerts ({step.alerts!.length})
            </div>
            {step.alerts!.map((a, i) => (
              <div
                key={i}
                style={{
                  fontSize: 8, color: "#fca5a5",
                  background: "#1a0505", border: "1px solid #7f1d1d",
                  borderRadius: 4, padding: "4px 8px", marginBottom: 3,
                }}
              >
                [{a.severity}] {a.metric}: {String(a.observed_value)} (threshold: {String(a.threshold)}) — {a.message}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// ── Main exported component ──────────────────────────────────────────────────
export interface LiveExecutionGraphProps {
  steps:       ExecutionGraphNode[];
  plan?:       PlanItem[];
  isStreaming: boolean;
}

export const LiveExecutionGraph: React.FC<LiveExecutionGraphProps> = ({
  steps,
  plan,
  isStreaming,
}) => {
  const [selectedStepId, setSelectedStepId] = useState<string | null>(null);

  useEffect(() => { injectStyles(); }, []);

  useEffect(() => {
    if (steps.length === 0) setSelectedStepId(null);
  }, [steps.length]);

  const selectedStep = selectedStepId
    ? (steps.find((s) => s.id === selectedStepId) ?? null)
    : null;

  if (steps.length === 0) {
    return (
      <div
        style={{
          height: 300, background: "#020617",
          borderRadius: 12, border: "1px solid #0f172a",
          display: "flex", flexDirection: "column",
          alignItems: "center", justifyContent: "center",
          textAlign: "center",
          fontFamily: "ui-monospace, monospace",
        }}
      >
        <Clock size={28} color="#1e293b" style={{ marginBottom: 10 }} />
        <p style={{ color: "#334155", fontSize: 11, fontWeight: 700, margin: 0 }}>
          No active execution graph
        </p>
        <p style={{ color: "#1e293b", fontSize: 9.5, marginTop: 6, maxWidth: 280 }}>
          Submit a directive to watch the LangGraph nodes and edges build live.
        </p>
      </div>
    );
  }

  const completedTasks = plan ? plan.filter((p) => p.status === "completed").length : 0;
  const graphHeight = selectedStep ? 360 : 440;

  return (
    <div style={{
      background:   "#020617",
      borderRadius: 12,
      border:       "1px solid #0f172a",
      overflow:     "hidden",
    }}>
      {/* Header bar */}
      <div style={{
        display:      "flex",
        alignItems:   "center",
        justifyContent: "space-between",
        padding:      "8px 14px",
        borderBottom: "1px solid #0f172a",
        fontFamily:   "ui-monospace, monospace",
      }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Layers size={13} color="#6366f1" />
          <span style={{
            color: "#f1f5f9", fontSize: 10, fontWeight: 700,
            textTransform: "uppercase", letterSpacing: "0.07em",
          }}>
            Live Execution Graph
          </span>
          <span style={{
            fontSize: 9, color: "#64748b",
            background: "#0f172a", border: "1px solid #1e293b",
            borderRadius: 4, padding: "1px 7px",
          }}>
            {steps.length} nodes
          </span>

          {plan && plan.length > 0 && (
            <span style={{
              fontSize: 9, color: "#d8b4fe",
              background: "#1e1b4b", border: "1px solid #4c1d95",
              borderRadius: 4, padding: "1px 7px",
            }}>
              {completedTasks}/{plan.length} tasks
            </span>
          )}

          {isStreaming && (
            <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 9, color: "#10b981" }}>
              <Loader2 size={10} className="animate-spin" />
              LIVE
            </span>
          )}
        </div>
      </div>

      {/* React Flow canvas */}
      <div style={{ height: graphHeight, transition: "height 0.3s ease" }}>
        <ReactFlowProvider>
          <GraphCanvas
            steps={steps}
            isStreaming={isStreaming}
            onNodeSelect={(step) => setSelectedStepId(step ? step.id : null)}
          />
        </ReactFlowProvider>
      </div>

      {/* Node inspector drawer */}
      {selectedStep && (
        <NodeInspector
          step={selectedStep}
          onClose={() => setSelectedStepId(null)}
        />
      )}
    </div>
  );
};
