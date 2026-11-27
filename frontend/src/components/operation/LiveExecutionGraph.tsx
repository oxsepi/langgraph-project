import React, { useState, useEffect, useCallback } from "react";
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
  Loader2,
  Clock,
  Terminal,
  ListTodo,
  Activity,
  Layers,
  X,
} from "lucide-react";
import { ExecutionGraphNode } from "./InteractiveExecutionGraph";
import { PlanItem } from "../../types/agent";

// ── Layout constants ─────────────────────────────────────────────────────────
const COL_GAP = 240;  // horizontal gap between columns
const ROW_H   = 110;  // vertical gap between parallel tool rows
const NODE_W  = 210;  // node width

// Fixed column indices (stable positions, no jumps during streaming)
const COL_IDX: Record<string, number> = {
  start:       0,
  plan:        1,
  tool_call:   2,
  tool_result: 3,
  ai_thought:  4,
  guard:       4,
  completed:   5,
  error:       5,
};

// ── Node color palette ───────────────────────────────────────────────────────
interface Palette { border: string; glow: string; icon: string }

const PALETTE: Record<string, Palette> = {
  start:       { border: "#3b82f6", glow: "#1d4ed8", icon: "#93c5fd" },
  plan:        { border: "#a855f7", glow: "#7c3aed", icon: "#d8b4fe" },
  tool_call:   { border: "#f59e0b", glow: "#b45309", icon: "#fcd34d" },
  tool_result: { border: "#10b981", glow: "#047857", icon: "#6ee7b7" },
  guard:       { border: "#ef4444", glow: "#b91c1c", icon: "#fca5a5" },
  ai_thought:  { border: "#6366f1", glow: "#4338ca", icon: "#a5b4fc" },
  completed:   { border: "#22c55e", glow: "#15803d", icon: "#86efac" },
  error:       { border: "#ef4444", glow: "#b91c1c", icon: "#fca5a5" },
};

// ── React Flow custom CSS overrides injected once ────────────────────────────
const RF_DARK_STYLES = `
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

// ── Custom Node component ────────────────────────────────────────────────────
function ExecutionFlowNode({ data, selected }: NodeProps) {
  const step       = data.step as ExecutionGraphNode;
  const isLatest   = !!data.isLatest;
  const isStreaming = !!data.isStreaming;

  const pal: Palette = PALETTE[step.type] ?? PALETTE.start;

  function NodeIcon() {
    if (isLatest && isStreaming) {
      return <Loader2 size={13} color={pal.icon} className="animate-spin" />;
    }
    const p = { size: 13, color: pal.icon };
    switch (step.type) {
      case "start":       return <Terminal {...p} />;
      case "plan":        return <ListTodo {...p} />;
      case "tool_call":   return <Wrench {...p} />;
      case "tool_result": return <Activity {...p} />;
      case "guard":       return <ShieldAlert {...p} />;
      case "ai_thought":  return <Brain {...p} />;
      case "completed":   return <CheckCircle2 {...p} />;
      case "error":       return <AlertOctagon {...p} />;
      default:            return <Activity {...p} />;
    }
  }

  return (
    <div
      style={{
        width:        NODE_W,
        background:   "#080f20",
        border:       `1.5px solid ${selected ? "#ffffff55" : pal.border}`,
        borderRadius: 10,
        padding:      "10px 13px",
        boxShadow:    `0 0 ${selected ? 22 : 12}px ${pal.glow}55`,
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
      <div style={{ display: "flex", alignItems: "center", gap: 7, marginBottom: 3 }}>
        <NodeIcon />
        <span style={{
          color:         "#f1f5f9",
          fontSize:      9.5,
          fontWeight:    700,
          textTransform: "uppercase",
          letterSpacing: "0.07em",
          lineHeight:    1.3,
        }}>
          {step.title}
        </span>
      </div>

      {/* Tool name */}
      {step.toolName && (
        <div style={{ marginLeft: 20, color: pal.icon, fontSize: 8.5, opacity: 0.9, marginBottom: 2 }}>
          {step.toolName}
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

      {/* Timestamp */}
      <div style={{ color: "#334155", fontSize: 7.5, marginTop: 5 }}>
        {step.timestamp}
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

// ── Layout builder: maps ExecutionGraphNode[] → ReactFlow nodes + edges ──────
function buildLayout(
  steps: ExecutionGraphNode[],
  isStreaming: boolean,
): { nodes: Node[]; edges: Edge[] } {
  const nodes: Node[] = [];
  const edges: Edge[] = [];

  if (steps.length === 0) return { nodes, edges };

  const latestId = steps[steps.length - 1].id;

  const startStep       = steps.find(s => s.type === "start");
  const planStep        = steps.find(s => s.type === "plan");
  const toolCallSteps   = steps.filter(s => s.type === "tool_call");
  const toolResultSteps = steps.filter(s => s.type === "tool_result");
  const aiThoughtStep   = steps.find(s => s.type === "ai_thought");
  const guardStep       = steps.find(s => s.type === "guard");
  const completedStep   = steps.find(s => s.type === "completed" || s.type === "error");

  // Vertical centering based on number of parallel tool rows
  const numRows  = Math.max(toolCallSteps.length, toolResultSteps.length, 1);
  const centerY  = ((numRows - 1) * ROW_H) / 2;

  // ── Helpers ──────────────────────────────────────────────────────────────
  function addNode(step: ExecutionGraphNode, colIdx: number, y: number) {
    nodes.push({
      id:       step.id,
      type:     "executionNode",
      position: { x: colIdx * COL_GAP, y },
      data:     { step, isLatest: step.id === latestId, isStreaming },
    });
  }

  function addEdge(src: string, tgt: string) {
    edges.push({
      id:       `e-${src}-${tgt}`,
      source:   src,
      target:   tgt,
      type:     "smoothstep",
      animated: isStreaming,
      markerEnd: {
        type:   MarkerType.ArrowClosed,
        width:  13,
        height: 13,
        color:  "#334155",
      },
      style: { stroke: "#334155", strokeWidth: 1.5 },
    });
  }

  // ── Place nodes in columns ────────────────────────────────────────────────
  if (startStep) {
    addNode(startStep, COL_IDX.start, centerY);
  }

  if (planStep) {
    addNode(planStep, COL_IDX.plan, centerY);
    if (startStep) addEdge(startStep.id, planStep.id);
  }

  // Tool calls: stacked vertically in col 2
  toolCallSteps.forEach((step, i) => {
    addNode(step, COL_IDX.tool_call, i * ROW_H);
    const parent = planStep ?? startStep;
    if (parent) addEdge(parent.id, step.id);
  });

  // Tool results: col 3, same row as matching tool_call
  toolResultSteps.forEach((step, i) => {
    addNode(step, COL_IDX.tool_result, i * ROW_H);
    if (toolCallSteps[i]) {
      addEdge(toolCallSteps[i].id, step.id);
    } else {
      const parent = planStep ?? startStep;
      if (parent) addEdge(parent.id, step.id);
    }
  });

  // Guard node (rarely emitted as explicit event, but supported)
  if (guardStep) {
    addNode(guardStep, COL_IDX.guard, centerY - ROW_H / 2);
    if (toolResultSteps.length > 0) {
      toolResultSteps.forEach(tr => addEdge(tr.id, guardStep.id));
    }
  }

  // AI thought / synthesis: col 4, centered
  if (aiThoughtStep) {
    addNode(aiThoughtStep, COL_IDX.ai_thought, centerY);
    const incomingSteps = guardStep
      ? [guardStep]
      : toolResultSteps.length > 0
        ? toolResultSteps
        : [planStep ?? startStep].filter(Boolean);
    incomingSteps.forEach(src => {
      if (src) addEdge(src.id, aiThoughtStep.id);
    });
  }

  // Completed / Error: col 5, centered
  if (completedStep) {
    addNode(completedStep, COL_IDX[completedStep.type] ?? COL_IDX.completed, centerY);
    const parent =
      aiThoughtStep ??
      guardStep ??
      (toolResultSteps.length > 0 ? toolResultSteps[toolResultSteps.length - 1] : undefined) ??
      planStep ??
      startStep;
    if (parent) addEdge(parent.id, completedStep.id);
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

  useEffect(() => {
    const { nodes: n, edges: e } = buildLayout(steps, isStreaming);
    setNodes(n);
    setEdges(e);
    // Smooth re-fit so newly appeared nodes are always visible
    setTimeout(() => fitView({ padding: 0.18, duration: 350 }), 60);
  }, [steps, isStreaming, setNodes, setEdges, fitView]);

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
      fitViewOptions={{ padding: 0.18 }}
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
          fontSize: 8.5, color: "#334155",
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
  const hasAlerts = step.alerts && step.alerts.length > 0;

  return (
    <div style={{
      borderTop:  "1px solid #0f172a",
      padding:    "12px 16px",
      background: "#020617",
      fontFamily: "ui-monospace, 'JetBrains Mono', monospace",
      overflowY:  "auto",
      maxHeight:  200,
    }}>
      {/* Inspector header */}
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
            <span style={{ color: pal.icon, fontSize: 9, opacity: 0.8 }}>
              [{step.toolName}]
            </span>
          )}
          <span style={{ color: "#475569", fontSize: 8 }}>{step.timestamp}</span>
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

      {/* Content grid */}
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
  isStreaming,
}) => {
  const [selectedStep, setSelectedStep] = useState<ExecutionGraphNode | null>(null);

  // Inject dark-theme CSS overrides once
  useEffect(() => { injectStyles(); }, []);

  // Clear inspector when streaming resets
  useEffect(() => {
    if (steps.length === 0) setSelectedStep(null);
  }, [steps.length]);

  // ── Empty state ────────────────────────────────────────────────────────────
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

  // ── Graph height shrinks when inspector is open ───────────────────────────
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
        gap:          10,
        padding:      "8px 14px",
        borderBottom: "1px solid #0f172a",
        fontFamily:   "ui-monospace, monospace",
      }}>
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

        {isStreaming && (
          <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 9, color: "#10b981" }}>
            <span style={{
              width: 5, height: 5, borderRadius: "50%",
              background: "#10b981", boxShadow: "0 0 6px #10b981",
              display: "inline-block",
              animation: "none",
            }} />
            LIVE
          </span>
        )}
      </div>

      {/* React Flow canvas */}
      <div style={{ height: graphHeight, transition: "height 0.3s ease" }}>
        <ReactFlowProvider>
          <GraphCanvas
            steps={steps}
            isStreaming={isStreaming}
            onNodeSelect={setSelectedStep}
          />
        </ReactFlowProvider>
      </div>

      {/* Node inspector drawer */}
      {selectedStep && (
        <NodeInspector
          step={selectedStep}
          onClose={() => setSelectedStep(null)}
        />
      )}
    </div>
  );
};
