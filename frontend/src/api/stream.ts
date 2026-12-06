import { AgentStreamEvent, AgentQueryRequest } from "../types/agent";

export interface StreamCallbacks {
  onEvent: (event: AgentStreamEvent) => void;
  onError?: (error: Error) => void;
  onFinish?: () => void;
}

/**
 * Execute real-time streaming query against FastAPI SSE endpoint (/api/agent/stream).
 * Uses fetch + ReadableStream reader to support POST with JSON payload.
 */
export async function streamAgentQuery(
  request: AgentQueryRequest,
  callbacks: StreamCallbacks,
  signal?: AbortSignal
): Promise<void> {
  const response = await fetch("/api/agent/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(request),
    signal,
  });

  if (!response.ok) {
    const errorText = await response.text().catch(() => response.statusText);
    const err = new Error(`Stream request failed (${response.status}): ${errorText}`);
    callbacks.onError?.(err);
    throw err;
  }

  if (!response.body) {
    const err = new Error("ReadableStream not supported or response body is empty");
    callbacks.onError?.(err);
    throw err;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || ""; // Retain incomplete line for next iteration

      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed || trimmed.startsWith(":")) {
          continue; // SSE comment or heartbeat line
        }

        if (trimmed.startsWith("data:")) {
          const dataStr = trimmed.slice(5).trim();
          if (dataStr === "[DONE]") {
            callbacks.onFinish?.();
            return;
          }

          try {
            const parsedEvent = JSON.parse(dataStr) as AgentStreamEvent;
            callbacks.onEvent(parsedEvent);
            // Let the browser paint this stage before the next SSE line is applied.
            await new Promise<void>((resolve) => {
              requestAnimationFrame(() => resolve());
            });
          } catch (parseErr) {
            console.warn("Failed to parse SSE data line:", dataStr, parseErr);
          }
        }
      }
    }

    callbacks.onFinish?.();
  } catch (err: unknown) {
    if (signal?.aborted) {
      // Stream aborted deliberately by client
      callbacks.onFinish?.();
      return;
    }
    const errorObj = err instanceof Error ? err : new Error(String(err));
    callbacks.onError?.(errorObj);
    throw errorObj;
  } finally {
    reader.releaseLock();
  }
}
