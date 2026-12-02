// WAOC-01: the stream client reads what ai-service writes (`api/sse.py`).
import { describe, expect, it, vi } from "vitest";

import { readEvent } from "./schemas";
import { readSse, type SseFrame } from "./sse";

const encoder = new TextEncoder();

function stream(...chunks: (string | Uint8Array)[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(typeof chunk === "string" ? encoder.encode(chunk) : chunk);
      }
      controller.close();
    },
  });
}

async function all(body: ReadableStream<Uint8Array>): Promise<SseFrame[]> {
  const found: SseFrame[] = [];
  for await (const frame of readSse(body)) found.push(frame);
  return found;
}

describe("readSse", () => {
  it("reads events, however the network cuts them", async () => {
    const text = 'event: token\ndata: {"text":"Chào"}\n\nevent: message.end\ndata: {}\n\n';
    const cuts = [1, 7, 20, text.length];
    const pieces = cuts.map((end, index) => text.slice(cuts[index - 1] ?? 0, end));

    expect(await all(stream(...pieces))).toEqual([
      { event: "token", data: '{"text":"Chào"}' },
      { event: "message.end", data: "{}" },
    ]);
  });

  it("keeps a character that is cut in two", async () => {
    const bytes = encoder.encode('event: token\ndata: {"text":"Đầm 🌸"}\n\n');
    for (let cut = 1; cut < bytes.length; cut++) {
      const found = await all(stream(bytes.slice(0, cut), bytes.slice(cut)));
      expect(found).toEqual([{ event: "token", data: '{"text":"Đầm 🌸"}' }]);
    }
  });

  it("ignores the pings and says that something arrived", async () => {
    const heard = vi.fn();
    const body = stream(": ping\n\n", 'event: token\ndata: {"text":"a"}\n\n', ": ping\n\n");

    const found: SseFrame[] = [];
    for await (const frame of readSse(body, { onChunk: heard })) found.push(frame);

    expect(found).toEqual([{ event: "token", data: '{"text":"a"}' }]);
    expect(heard).toHaveBeenCalledTimes(3);
  });

  it("accepts every line ending, and a space or none after the colon", async () => {
    expect(await all(stream("event:a\r\ndata:1\r\n\r\nevent: b\rdata: 2\r\r"))).toEqual([
      { event: "a", data: "1" },
      { event: "b", data: "2" },
    ]);
  });

  it("joins the data lines of one event, and names a bare event `message`", async () => {
    expect(await all(stream("data: a\ndata: b\n\n"))).toEqual([
      { event: "message", data: "a\nb" },
    ]);
  });

  it("drops an event the stream ends in the middle of", async () => {
    expect(await all(stream("event: a\ndata: 1\n\nevent: b\ndata: 2"))).toEqual([
      { event: "a", data: "1" },
    ]);
  });

  it("stops at once when told to, even while nothing arrives", async () => {
    const silent = new ReadableStream<Uint8Array>({ pull: () => new Promise(() => {}) });
    const controller = new AbortController();
    const reading = all2(silent, controller.signal);

    controller.abort(new DOMException("stalled", "TimeoutError"));

    await expect(reading).rejects.toMatchObject({ name: "TimeoutError" });
  });
});

async function all2(body: ReadableStream<Uint8Array>, signal: AbortSignal) {
  const found: SseFrame[] = [];
  for await (const frame of readSse(body, { signal })) found.push(frame);
  return found;
}

describe("readEvent", () => {
  const read = (event: string, data: unknown) => readEvent({ event, data: JSON.stringify(data) });

  it("reads the events of a guest's answer", () => {
    expect(read("token", { text: "a" })).toEqual({ type: "token", text: "a" });
    expect(read("message.replace", { text: "b" })).toEqual({ type: "message.replace", text: "b" });
    expect(read("tool.start", { tool: "faq_policy", label: "x" })).toEqual({
      type: "tool.start",
      tool: "faq_policy",
    });
    expect(read("tool.end", { tool: "faq_policy", ok: true })).toEqual({ type: "tool.end" });
    expect(read("error", { code: "LLM_UNAVAILABLE", message: "x" })).toEqual({
      type: "error",
      code: "LLM_UNAVAILABLE",
    });
    expect(read("message.end", { message_id: "m" })).toEqual({ type: "end" });
  });

  it("reads the events of a signed-in Customer's answer", () => {
    const action = { action_id: "a", tool: "add_to_cart", summary: "s", expires_at: "2026-12-02" };
    expect(read("action.pending", action)).toEqual({ type: "action.pending", action });
    const result = { action_id: "a", status: "CONFIRMED", ok: true, summary: "s" };
    expect(read("action.result", result)).toEqual({ type: "action.result", result });
    const outfit = { type: "outfit", outfit_id: "o", sets: [] };
    expect(read("card.outfit", outfit)).toEqual({ type: "card.outfit", card: outfit });
  });

  it("leaves out what the chat does not show", () => {
    expect(read("message.start", { message_id: "m" })).toBeNull();
    expect(read("something.new", {})).toBeNull();
  });

  it("refuses data that does not fit its event", () => {
    expect(() => read("token", { words: "a" })).toThrow();
    expect(() => readEvent({ event: "token", data: "not json" })).toThrow();
    expect(() => read("card.products", { type: "products", items: [{ slug: 1 }] })).toThrow();
    expect(() => read("action.pending", {})).toThrow();
    expect(() => read("action.result", { action_id: "a", status: "DONE", ok: true, summary: "" })).toThrow();
  });
});
