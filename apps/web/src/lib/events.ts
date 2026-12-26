// Fetch supports a POST body, same-origin credentials and explicit cancellation.
// Assemble UTF-8, CRLF and multiline fields before decoding the JSON payload.
export async function* readEvents(response: Response, onChunk?: () => void) {
  if (
    !response.body ||
    !response.headers.get("content-type")?.startsWith("text/event-stream")
  )
    throw new Error("Invalid event stream");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      onChunk?.();
      const frames = (buffer + value).replaceAll("\r\n", "\n").split("\n\n");
      buffer = frames.pop() ?? "";
      if (buffer.length > 1024 * 1024) throw new Error("Invalid frame");
      for (const frame of frames) {
        let id = "",
          event = "";
        const lines: string[] = [];
        for (const line of frame.split("\n")) {
          if (line.startsWith("id:")) id = line.slice(3).trim();
          if (line.startsWith("event:")) event = line.slice(6).trim();
          if (line.startsWith("data:")) lines.push(line.slice(5).trimStart());
        }
        if (event && lines.length) yield { id, event, data: lines.join("\n") };
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined);
  }
}
