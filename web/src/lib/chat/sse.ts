/**
 * Reads a `text/event-stream` body (B5 6-1). `EventSource` cannot be used: the chat needs POST
 * and headers (B5 5-2).
 */
export type SseFrame = { event: string; data: string };

export type ReadOptions = {
  /** Ends the reading with the signal's reason, even while nothing arrives. */
  signal?: AbortSignal;
  /** Hears of every piece that arrives, pings included. */
  onChunk?: () => void;
};

// A lone "\r" ends a line only once it is clear that no "\n" follows it.
const LINE_END = /\r\n|\n|\r(?=[\s\S])/;

/**
 * The events of the stream, as they arrive. Comment lines (the server's pings) yield nothing,
 * and an event the stream ends in the middle of is dropped.
 */
export async function* readSse(
  body: ReadableStream<Uint8Array>,
  { signal, onChunk }: ReadOptions = {},
): AsyncGenerator<SseFrame> {
  const reader = body.getReader();
  // Cancelling a stream that has already failed says so again; the first failure is reported.
  const cancel = () => void reader.cancel().catch(() => {});
  signal?.addEventListener("abort", cancel);
  const decoder = new TextDecoder();
  let buffer = "";
  let event = "";
  let data: string[] = [];
  try {
    for (let finished = false; !finished; ) {
      signal?.throwIfAborted();
      const { done, value } = await reader.read();
      signal?.throwIfAborted(); // a cancelled read looks like the end of the stream
      if (done) {
        finished = true;
        // A carriage return that nothing follows ends its line after all.
        buffer += decoder.decode();
        if (buffer.endsWith("\r")) buffer += "\n";
      } else {
        onChunk?.();
        // `stream`: a character cut in two by the network waits for its second half.
        buffer += decoder.decode(value, { stream: true });
      }
      for (let end = LINE_END.exec(buffer); end; end = LINE_END.exec(buffer)) {
        const line = buffer.slice(0, end.index);
        buffer = buffer.slice(end.index + end[0].length);
        if (line === "") {
          if (data.length) yield { event: event || "message", data: data.join("\n") };
          event = "";
          data = [];
          continue;
        }
        const colon = line.indexOf(":");
        if (colon === 0) continue; // a comment
        const field = colon < 0 ? line : line.slice(0, colon);
        const text = colon < 0 ? "" : line.slice(colon + 1).replace(/^ /, "");
        if (field === "event") event = text;
        else if (field === "data") data.push(text);
      }
    }
  } finally {
    signal?.removeEventListener("abort", cancel);
    cancel(); // the caller may stop before the stream does
  }
}
