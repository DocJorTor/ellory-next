const API_BASE =
  process.env.NEXT_PUBLIC_ELLORY_API ?? "http://127.0.0.1:8000";

export type SSEEvent = { event: string; data: string };

export async function* streamGenerate(
  idea: string,
  signal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const res = await fetch(`${API_BASE}/generate/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ idea }),
    signal,
  });
  if (!res.ok || !res.body) {
    const text = await res.text().catch(() => "");
    throw new Error(`stream failed: ${res.status} ${text}`);
  }
  yield* _consumeSSE(res.body);
}

export async function* streamResume(
  projectId: string,
  signal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/resume/stream`, {
    method: "POST",
    signal,
  });
  if (!res.ok || !res.body) {
    const text = await res.text().catch(() => "");
    throw new Error(`resume failed: ${res.status} ${text}`);
  }
  yield* _consumeSSE(res.body);
}

export async function* streamCheckpoint(
  projectId: string,
  featureName: string | null,
  description?: string,
  signal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const body: Record<string, unknown> = { feature_name: featureName };
  if (description) body.description = description;
  const res = await fetch(`${API_BASE}/projects/${projectId}/checkpoint/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) {
    const text = await res.text().catch(() => "");
    throw new Error(`checkpoint stream failed: ${res.status} ${text}`);
  }
  yield* _consumeSSE(res.body);
}

function parseBlock(raw: string): SSEEvent | null {
  let event = "message";
  let data = "";
  for (const line of raw.split("\n")) {
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) {
      if (data) data += "\n";
      data += line.slice(5).replace(/^ /, "");
    }
  }
  return data ? { event, data } : null;
}

async function* _consumeSSE(body: ReadableStream<Uint8Array>): AsyncGenerator<SSEEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        if (buffer.trim()) {
          const ev = parseBlock(buffer);
          if (ev) yield ev;
        }
        break;
      }
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
      let idx: number;
      while ((idx = buffer.indexOf("\n\n")) !== -1) {
        const raw = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        if (!raw) continue;
        const ev = parseBlock(raw);
        if (ev) yield ev;
      }
    }
  } finally {
    reader.releaseLock();
  }
}

