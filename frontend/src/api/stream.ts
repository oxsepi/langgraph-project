import { AgentStreamEvent, AgentQueryRequest } from "../types/agent";
import { getAuthToken } from "./authStorage";

export interface StreamCallbacks {
  onEvent: (event: AgentStreamEvent) => void;
  onError?: (error: Error) => void;
  onFinish?: () => void;
}

/**
 * Execute real-time streaming query against FastAPI WebSocket endpoint (/api/agent/ws/stream).
 * WebSocket frames bypass HTTP proxy / antivirus / browser SSE buffering so every LangGraph stage
 * renders immediately as it executes.
 */
export function streamAgentQuery(
  request: AgentQueryRequest,
  callbacks: StreamCallbacks,
  signal?: AbortSignal
): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      callbacks.onFinish?.();
      resolve();
      return;
    }

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const token = getAuthToken();
    const tokenQuery = token ? `?token=${encodeURIComponent(token)}` : "";
    const wsUrl = `${protocol}//${window.location.host}/api/agent/ws/stream${tokenQuery}`;
    const ws = new WebSocket(wsUrl);

    let settled = false;
    let receivedDone = false;

    const cleanup = () => {
      if (signal) {
        signal.removeEventListener("abort", handleAbort);
      }
    };

    const finishSuccess = () => {
      if (settled) return;
      settled = true;
      cleanup();
      callbacks.onFinish?.();
      resolve();
    };

    const finishError = (err: Error) => {
      if (settled) return;
      settled = true;
      cleanup();
      callbacks.onError?.(err);
      reject(err);
    };

    const handleAbort = () => {
      if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
        ws.close(1000, "Aborted by user");
      }
      finishSuccess();
    };

    if (signal) {
      signal.addEventListener("abort", handleAbort, { once: true });
    }

    ws.onopen = () => {
      ws.send(JSON.stringify(request));
    };

    ws.onmessage = (evt: MessageEvent) => {
      if (typeof evt.data !== "string") return;
      try {
        const parsed = JSON.parse(evt.data) as AgentStreamEvent | { event: "done" };
        if (parsed.event === "done") {
          receivedDone = true;
          if (ws.readyState === WebSocket.OPEN) {
            ws.close(1000, "Completed");
          }
          finishSuccess();
          return;
        }
        callbacks.onEvent(parsed as AgentStreamEvent);
      } catch (parseErr) {
        console.warn("Failed to parse WebSocket event:", evt.data, parseErr);
      }
    };

    ws.onerror = () => {
      if (signal?.aborted || receivedDone) return;
      finishError(new Error("WebSocket connection error while streaming agent execution."));
    };

    ws.onclose = (closeEvent) => {
      if (settled) return;
      if (signal?.aborted || receivedDone || closeEvent.code === 1000) {
        finishSuccess();
      } else {
        finishError(
          new Error(
            `WebSocket stream closed unexpectedly (code ${closeEvent.code}${
              closeEvent.reason ? `: ${closeEvent.reason}` : ""
            }).`
          )
        );
      }
    };
  });
}
