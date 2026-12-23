export const API =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000/api/v1";
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + path, { ...init, cache: "no-store" });
  if (!response.ok)
    throw new Error(
      response.status === 404
        ? "Không tìm thấy văn bản."
        : `Yêu cầu thất bại (${response.status}). Vui lòng thử lại.`,
    );
  return response.json();
}
export async function streamChat(
  question: string,
  signal: AbortSignal,
  onEvent: (event: string, data: Record<string, unknown>) => void,
) {
  const response = await fetch(API + "/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
    signal,
  });
  if (!response.ok || !response.body)
    throw new Error("Không thể kết nối trợ lý. Kiểm tra backend và thử lại.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let completed = false;
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let match: RegExpExecArray | null;
      while ((match = /\r?\n\r?\n/.exec(buffer))) {
        const block = buffer.slice(0, match.index);
        buffer = buffer.slice(match.index + match[0].length);
        let event = "message";
        const data: string[] = [];
        for (const line of block.split(/\r?\n/)) {
          if (line.startsWith("event:")) event = line.slice(6).trim();
          if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
        }
        if (data.length) {
          onEvent(event, JSON.parse(data.join("\n")));
          if (event === "done" || event === "error") completed = true;
        }
      }
      if (done) break;
    }
    if (!completed) throw new Error("Kết nối bị ngắt trước khi hoàn tất.");
  } finally {
    reader.releaseLock();
  }
}
