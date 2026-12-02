// A stand-in for ai-service for the chat tests: the answers of `ChatApi`, as scripts.
import { vi, type Mock } from "vitest";

import { ApiError } from "@/lib/api/errors";
import type { ChatApi } from "@/lib/chat/api";
import { createChat, type ChatOptions } from "@/lib/chat/store";
import type { ChatStorage, SavedChat, Turn } from "@/lib/chat/storage";

export const MESSAGE = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;

type Frame = [event: string, data: unknown];

const encoder = new TextEncoder();

/** `text/event-stream` as ai-service writes it (`api/sse.py`). */
export function frames(list: Frame[]): string {
  return list.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join("");
}

/** A streamed answer; `last` is what the stream does after the frames. */
export function answer(
  list: Frame[],
  { chunks = 1, last = "close" }: { chunks?: number; last?: "close" | "hang" } = {},
): Response {
  const bytes = encoder.encode(frames(list));
  const size = Math.ceil(bytes.length / chunks);
  let at = 0;
  const body = new ReadableStream<Uint8Array>({
    pull(controller) {
      if (at < bytes.length) {
        controller.enqueue(bytes.slice(at, at + size));
        at += size;
      } else if (last === "close") {
        controller.close();
      } else {
        return new Promise(() => {}); // silent for ever
      }
    },
  });
  return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
}

/** The events of a plain answer in words. */
export function says(...words: string[]): Frame[] {
  return [
    ["message.start", { message_id: MESSAGE(9) }],
    ...words.map((text): Frame => ["token", { text }]),
    ["message.end", { message_id: MESSAGE(9) }],
  ];
}

export const productCard = (...items: object[]): Frame => [
  "card.products",
  {
    type: "products",
    action: "view",
    items: items.map((item) => ({
      product_id: MESSAGE(1),
      slug: "may-silk-dress",
      name: "Đầm Lụa Dài Mây",
      thumbnail_url: "http://media.test/may-silk-dress/0-0.svg",
      price: 649_000,
      sale_price: null,
      in_stock: true,
      try_on_enabled: true,
      ...item,
    })),
  },
];

export const refusal = (status: number, code: string, extra: object = {}) =>
  new ApiError(code, status, [], { code, status, ...extra });

export const savedChat = (change: Partial<SavedChat> = {}): SavedChat => ({
  session: "s",
  conversation: MESSAGE(1),
  product: null,
  productName: null,
  limitUntil: null,
  created: Date.now(),
  ...change,
});

/** The storage of a browser with one tab; `change` and `otherTurn` play the other tabs. */
type MemoryStorage = ChatStorage & {
  value: SavedChat | null;
  turn: Turn | null;
  rival: boolean;
  change(value: SavedChat | null): void;
  otherTurn(turn: Turn | null): void;
};

export function memoryStorage(initial: SavedChat | null = null) {
  const watchers = new Set<(what: "chat" | "turn") => void>();
  const storage: MemoryStorage = {
    value: initial,
    turn: null as Turn | null,
    /** Another tab writes its turn over ours at once, as a tab that clicked at the same time. */
    rival: false,
    read: () => storage.value,
    write: (value: SavedChat | null) => {
      storage.value = value;
    },
    readTurn: () => storage.turn,
    writeTurn: (turn: Turn | null) => {
      storage.turn = turn && storage.rival ? { tab: "rival", until: turn.until } : turn;
    },
    watch(listener: (what: "chat" | "turn") => void) {
      watchers.add(listener);
      return () => {
        watchers.delete(listener);
      };
    },
    /** Another tab saves a chat (or forgets it, with `null`). */
    change(value: SavedChat | null) {
      storage.value = value;
      watchers.forEach((listener) => listener("chat"));
    },
    /** Another tab starts or ends answering a message. */
    otherTurn(turn: Turn | null) {
      storage.turn = turn;
      watchers.forEach((listener) => listener("turn"));
    },
  };
  return storage;
}

export type FakeAi = ReturnType<typeof fakeAi>;

type Mocked = { [Route in keyof ChatApi]: Mock<ChatApi[Route]> };

/** Every route works unless a test replaces it. */
export function fakeAi(routes: Partial<Mocked> = {}): Mocked {
  let sessions = 0;
  const api = {
    createSession: vi.fn<ChatApi["createSession"]>(async () => `session-${++sessions}`),
    createConversation: vi.fn<ChatApi["createConversation"]>(async (_session, product) => ({
      id: MESSAGE(1),
      page_context: product ? { product_slug: product, product_name: "Đầm Ngắn Linh Lan" } : null,
    })),
    listMessages: vi.fn<ChatApi["listMessages"]>(async () => []),
    send: vi.fn<ChatApi["send"]>(async () => answer(says("Chào bạn"))),
    ...routes,
  };
  return api;
}

export function newChat(api: ChatApi, storage = memoryStorage(), options: ChatOptions = {}) {
  return { chat: createChat(api, storage, options), storage };
}

/** An answer the test lets go on when it wants. */
export function gated(list: [string, unknown][]) {
  let finish!: () => void;
  const gate = new Promise<void>((resolve) => (finish = resolve));
  const encode = (text: string) => new TextEncoder().encode(text);
  const response = new Response(
    new ReadableStream<Uint8Array>({
      async start(controller) {
        controller.enqueue(encode(frames(list.slice(0, 1))));
        await gate;
        controller.enqueue(encode(frames(list.slice(1))));
        controller.close();
      },
    }),
  );
  return { response, finish };
}

/** Lets promises and timers of the test settle. */
export const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
