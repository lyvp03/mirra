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
      name: "May Silk Dress",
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

type Routes = Required<ChatApi>;
type GuestRoute = "createSession" | "createConversation" | "listMessages" | "send" | "supportCode";
type Mocked = { [Route in GuestRoute]: Mock<Routes[Route]> };
type UserMocked = { [Route in keyof Routes]: Mock<Routes[Route]> };

/** Every route works unless a test replaces it. */
export function fakeAi(routes: Partial<Mocked> = {}): Mocked {
  let sessions = 0;
  const api = {
    createSession: vi.fn<ChatApi["createSession"]>(async () => `session-${++sessions}`),
    createConversation: vi.fn<ChatApi["createConversation"]>(async (_session, product) => ({
      id: MESSAGE(1),
      page_context: product ? { product_slug: product, product_name: "Linh Lan Dress" } : null,
    })),
    listMessages: vi.fn<ChatApi["listMessages"]>(async () => []),
    send: vi.fn<ChatApi["send"]>(async () => answer(says("Chào bạn"))),
    supportCode: vi.fn<ChatApi["supportCode"]>(async () => SUPPORT_CODE),
    ...routes,
  };
  return api;
}

/** ai-service as a signed-in Customer sees it: no conversation yet, unless a test says so. */
export function fakeUserAi(routes: Partial<UserMocked> = {}): UserMocked {
  return {
    ...fakeAi({ createSession: vi.fn(async () => CUSTOMER_ID) }),
    latestConversation: vi.fn<Routes["latestConversation"]>(async () => null),
    decide: vi.fn<Routes["decide"]>(async () => answer(says("Xong"))),
    ...routes,
  };
}

/** The code ai-service gives a conversation (ADR 0046). */
export const SUPPORT_CODE = "ABCD-2345";

export const CUSTOMER_ID = "5f0c1f0e-0000-4000-8000-000000000001";
export const ACTION = MESSAGE(7);

/** `action.pending` as ai-service sends it, waiting `minutes` from now. */
export const pending = (minutes = 10, extra: object = {}): Frame => [
  "action.pending",
  {
    action_id: ACTION,
    tool: "add_to_cart",
    summary: "Thêm Linh Lan Dress (Kem, S) x1 vào giỏ",
    expires_at: new Date(Date.now() + minutes * 60_000).toISOString(),
    ...extra,
  },
];

/** `action.result` as ai-service sends it (ADR 0021). */
export const result = (status: string, ok: boolean, summary = "Thêm Linh Lan Dress vào giỏ"): Frame => [
  "action.result",
  { action_id: ACTION, status, ok, summary },
];

export const outfitCard = (...sets: object[]): Frame => [
  "card.outfit",
  {
    type: "outfit",
    outfit_id: MESSAGE(8),
    sets: sets.map((set, index) => ({
      index: index + 1,
      reason: "Hợp đi làm",
      items: [
        {
          variant_id: "variant-top",
          product_slug: "suong-blouse",
          name: "Suong Blouse",
          color: "Kem",
          price: 445_000,
          image_url: "http://media.test/suong-blouse/0-0.svg",
          in_stock: true,
          try_on_enabled: true,
        },
        {
          variant_id: "variant-bottom",
          product_slug: "mai-pleated-skirt",
          name: "Mai Pleated Skirt",
          color: "Đen",
          price: 595_000,
          image_url: "http://media.test/mai-pleated-skirt/0-0.svg",
          in_stock: true,
          try_on_enabled: false,
        },
      ],
      ...set,
    })),
  },
];

export function newChat(api: ChatApi, storage = memoryStorage(), options: ChatOptions = {}) {
  return { chat: createChat(api, storage, options), storage };
}

/** An answer the test lets go on when it wants, after its first `before` events. */
export function gated(list: [string, unknown][], before = 1) {
  let finish!: () => void;
  const gate = new Promise<void>((resolve) => (finish = resolve));
  const encode = (text: string) => new TextEncoder().encode(text);
  const response = new Response(
    new ReadableStream<Uint8Array>({
      async start(controller) {
        controller.enqueue(encode(frames(list.slice(0, before))));
        await gate;
        controller.enqueue(encode(frames(list.slice(before))));
        controller.close();
      },
    }),
  );
  return { response, finish };
}

/** Lets promises and timers of the test settle. */
export const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
