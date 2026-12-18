// WAOC-01: the guest chat across a conversation: the session, the streamed answer, and what
// each refusal leaves behind.
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  answer,
  fakeAi,
  MESSAGE,
  memoryStorage,
  newChat,
  productCard,
  refusal,
  says,
  settle,
} from "@/test/chat";

import { hasSaid, INTERRUPTED, type AssistantEntry } from "./store";

afterEach(() => vi.restoreAllMocks());

const reply = (chat: ReturnType<typeof newChat>["chat"]) =>
  chat.getState().messages.at(-1) as AssistantEntry;

async function ready(api = fakeAi(), page: string | null = null, saved = memoryStorage()) {
  const made = newChat(api, saved);
  made.chat.open(page);
  await vi.waitFor(() => expect(made.chat.getState().status).toBe("ready"));
  return { ...made, api };
}

describe("opening", () => {
  it("does nothing until the chat is opened, then asks for one session and one conversation", async () => {
    const api = fakeAi();
    const { chat } = newChat(api, memoryStorage());
    expect(api.createSession).not.toHaveBeenCalled();

    chat.open(null);
    chat.open(null);
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));

    expect(api.createSession).toHaveBeenCalledTimes(1);
    expect(api.createConversation).toHaveBeenCalledExactlyOnceWith("session-1", null);
    expect(chat.getState()).toMatchObject({ open: true, topic: null, messages: [], block: null });
  });

  it("keeps the session of this tab for later conversations and after a reload", async () => {
    const { chat, storage, api } = await ready(fakeAi(), "linh-lan-dress");
    expect(chat.getState().topic).toEqual({ slug: "linh-lan-dress", name: "Linh Lan Dress" });
    expect(storage.value).toEqual({
      session: "session-1",
      conversation: MESSAGE(1),
      product: "linh-lan-dress",
      productName: "Linh Lan Dress",
      limitUntil: null,
      created: expect.any(Number),
    });

    // A new page of the same tab: the conversation and its history come back.
    api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Còn size S không?", cards: null },
      { id: MESSAGE(6), role: "ASSISTANT", content: "Còn bạn nhé.", cards: null },
    ]);
    const again = newChat(api, storage).chat;
    again.open(null);
    await vi.waitFor(() => expect(again.getState().status).toBe("ready"));

    expect(api.createSession).toHaveBeenCalledTimes(1);
    expect(api.listMessages).toHaveBeenCalledWith("session-1", MESSAGE(1));
    expect(again.getState().messages.map((entry) => entry.role)).toEqual(["user", "assistant"]);
    expect(again.getState().topic?.name).toBe("Linh Lan Dress");
  });

  it("starts again when the stored conversation is gone", async () => {
    const saved = memoryStorage({
      session: "old",
      conversation: MESSAGE(7),
      product: null,
      productName: null,
      limitUntil: null,
      created: Date.now(),
    });
    const api = fakeAi({
      listMessages: vi.fn(async () => {
        throw refusal(404, "NOT_FOUND");
      }),
    });

    const { chat } = await ready(api, null, saved);

    expect(api.createConversation).toHaveBeenCalledWith("old", null);
    expect(chat.getState().messages).toEqual([]);
  });

  it("takes a new session when the stored one has run out", async () => {
    const saved = memoryStorage({
      session: "old",
      conversation: null,
      product: null,
      productName: null,
      limitUntil: null,
      created: Date.now(),
    });
    const api = fakeAi();
    api.createConversation.mockRejectedValueOnce(refusal(401, "GUEST_SESSION_INVALID"));

    const { chat } = await ready(api, null, saved);

    expect(api.createSession).toHaveBeenCalledTimes(1);
    expect(api.createConversation).toHaveBeenLastCalledWith("session-1", null);
    expect(chat.getState().block).toBeNull();
  });

  it.each([
    ["FEATURE_DISABLED", { kind: "disabled" }, null],
    ["GUEST_SESSION_INVALID", { kind: "expired" }, null],
    ["RATE_LIMITED", null, "RATE_LIMITED"],
  ])("says why it cannot start (%s), and tries again when asked", async (code, block, error) => {
    const api = fakeAi();
    api.createSession.mockRejectedValueOnce(refusal(429, code));
    const { chat } = newChat(api);

    chat.open(null);
    await vi.waitFor(() => expect(chat.getState().status).toBe("failed"));

    expect(chat.getState()).toMatchObject({ block, error });
    if (code === "GUEST_SESSION_INVALID") return;
    chat.retry(null);
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));
    expect(chat.getState()).toMatchObject({ block: null, error: null });
  });

  it("logs and shows an internal error for an answer it cannot read", async () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    const api = fakeAi({
      createSession: vi.fn(async () => {
        throw new TypeError("broken");
      }),
    });
    const { chat } = newChat(api);

    chat.open(null);
    await vi.waitFor(() => expect(chat.getState().error).toBe("INTERNAL_ERROR"));

    expect(logged).toHaveBeenCalled();
  });
});

describe("the product page", () => {
  it("follows the page while nothing has been said, and never after", async () => {
    const { chat, api } = await ready(fakeAi(), "linh-lan-dress");

    chat.visit("may-silk-dress");
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));
    expect(chat.getState().topic?.slug).toBe("may-silk-dress");
    expect(api.createConversation).toHaveBeenLastCalledWith("session-1", "may-silk-dress");
    expect(api.createSession).toHaveBeenCalledTimes(1);

    await chat.send("Còn size S không?");
    chat.visit("linh-lan-dress");
    await settle();
    expect(chat.getState().topic?.slug).toBe("may-silk-dress");
    expect(api.createConversation).toHaveBeenCalledTimes(2);
  });

  it("opens a conversation on the product asked about, but never twice on the same one", async () => {
    const { chat, api } = await ready(fakeAi(), "linh-lan-dress");
    await chat.send("Còn size S không?");

    chat.askAbout("linh-lan-dress", { size: true });
    expect(chat.getState()).toMatchObject({ open: true, askingSize: true });
    expect(api.createConversation).toHaveBeenCalledTimes(1);
    expect(hasSaid(chat.getState())).toBe(true);

    chat.askAbout("may-silk-dress");
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));
    expect(chat.getState().topic?.slug).toBe("may-silk-dress");
    expect(chat.getState().messages).toEqual([]);
  });

  it("says it replaced a conversation with messages also after a reload or in a new tab", async () => {
    const { chat, storage, api } = await ready(fakeAi(), null);
    await chat.send("Xin chào");

    // Another page load: nothing of the conversation is in memory until the panel opens.
    const later = newChat(api, storage).chat;
    later.askAbout("may-silk-dress", { size: true });
    await vi.waitFor(() => expect(later.getState().status).toBe("ready"));

    expect(later.getState()).toMatchObject({ renewed: true, topic: { slug: "may-silk-dress" } });
  });

  it("does not call an empty conversation replaced after a reload", async () => {
    const { storage, api } = await ready(fakeAi(), null);

    const later = newChat(api, storage).chat;
    later.askAbout("may-silk-dress", { size: true });
    await vi.waitFor(() => expect(later.getState().status).toBe("ready"));

    expect(later.getState().renewed).toBe(false);
  });

  it("leaves what was said when the limit is used up", async () => {
    const api = fakeAi();
    const { chat } = await ready(api);
    api.send.mockRejectedValueOnce(
      refusal(429, "CHAT_LIMIT_REACHED", { reset_at: "2999-01-01T00:00:00+07:00" }),
    );
    await chat.send("Xin chào");

    chat.askAbout("linh-lan-dress");

    expect(chat.getState().open).toBe(true);
    expect(api.createConversation).toHaveBeenCalledTimes(1);
  });
});

describe("a new conversation on request", () => {
  async function talked() {
    let count = 0;
    const api = fakeAi();
    const create = api.createConversation.getMockImplementation()!;
    api.createConversation.mockImplementation(async (...args) => ({
      ...(await create(...args)),
      id: MESSAGE(++count), // each conversation its own
    }));
    const made = await ready(api, "linh-lan-dress");
    await made.chat.send("Còn size S không?");
    made.api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Còn size S không?", cards: null },
      { id: MESSAGE(6), role: "ASSISTANT", content: "Chào bạn", cards: null },
    ]);
    made.chat.renew(null);
    await vi.waitFor(() => expect(made.chat.getState().status).toBe("ready"));
    return made;
  }

  it("starts empty in the same session, and can go back to what was said", async () => {
    const { chat, api, storage } = await talked();
    const old = MESSAGE(1);
    expect(chat.getState()).toMatchObject({ messages: [], topic: null, renewed: true, canGoBack: true });
    expect(storage.value?.conversation).not.toBe(old);
    expect(api.createSession).toHaveBeenCalledTimes(1);

    chat.goBack();
    await vi.waitFor(() => expect(chat.getState().messages).toHaveLength(2));
    expect(api.listMessages).toHaveBeenLastCalledWith("session-1", old);
    expect(storage.value).toMatchObject({ conversation: old, product: "linh-lan-dress", said: true });
    expect(chat.getState()).toMatchObject({ renewed: false, canGoBack: false });
  });

  it("still goes back to what was said after moving to a product page", async () => {
    const { chat, storage } = await talked();
    chat.visit("may-silk-dress");
    await vi.waitFor(() => expect(chat.getState().topic?.name).toBeTruthy());
    expect(chat.getState().canGoBack).toBe(true);

    chat.goBack();
    expect(storage.value?.conversation).toBe(MESSAGE(1));
  });

  it("does not go back once something was said in the new one", async () => {
    const { chat, storage } = await talked();
    await chat.send("Tìm áo");
    const current = storage.value?.conversation;

    chat.goBack();
    expect(storage.value?.conversation).toBe(current);
  });
});

describe("a message", () => {
  it("is answered in words, a status line and a product card, as they arrive", async () => {
    const seen: string[] = [];
    const api = fakeAi({
      send: vi.fn(async () =>
        answer(
          [
            ["message.start", { message_id: MESSAGE(9) }],
            ["tool.start", { tool: "search_products", label: "Đang tìm sản phẩm" }],
            ["tool.end", { tool: "search_products", ok: true }],
            productCard({}, { slug: "linh-lan-dress", name: "Linh Lan Dress" }),
            ["token", { text: "Mirra gợi ý " }],
            ["token", { text: "hai mẫu 🌸" }],
            ["message.end", { message_id: MESSAGE(9) }],
          ],
          { chunks: 5 },
        ),
      ),
    });
    const { chat } = await ready(api);
    chat.subscribe(() => seen.push(reply(chat)?.tool ?? ""));
    chat.setDraft("  tìm đầm đi tiệc ");

    const sending = chat.send();
    expect(chat.getState()).toMatchObject({ busy: true, draft: "" });
    expect(chat.getState().messages.map((entry) => entry.role)).toEqual(["user", "assistant"]);
    await sending;

    expect(api.send).toHaveBeenCalledWith("session-1", MESSAGE(1), "tìm đầm đi tiệc", expect.anything());
    expect(seen).toContain("search_products");
    const { text, cards, pending, tool, error } = reply(chat);
    expect(text).toBe("Mirra gợi ý hai mẫu 🌸");
    const [card] = cards;
    expect(card.type === "products" && card.items.map((item) => item.slug)).toEqual([
      "may-silk-dress",
      "linh-lan-dress",
    ]);
    expect({ pending, tool, error }).toEqual({ pending: false, tool: null, error: null });
    expect(chat.getState().busy).toBe(false);
  });

  it("sends nothing when it is empty, too busy, or the chat is not ready", async () => {
    const { chat, api } = await ready();

    await chat.send("   ");
    await chat.send("\u0000");
    expect(api.send).not.toHaveBeenCalled();

    const first = chat.send("Xin chào");
    await chat.send("Một tin nữa");
    await first;
    expect(api.send).toHaveBeenCalledTimes(1);
  });

  it("sends a suggestion as it is and leaves the draft alone", async () => {
    const { chat, api } = await ready();
    chat.setDraft("đang gõ dở");

    await chat.send("Phí giao hàng tính thế nào?");

    expect(api.send.mock.calls[0][2]).toBe("Phí giao hàng tính thế nào?");
    expect(chat.getState().draft).toBe("đang gõ dở");
  });

  it("shows the safe text when the output check replaced the answer", async () => {
    const api = fakeAi({
      send: vi.fn(async () =>
        answer([
          ["message.start", { message_id: MESSAGE(9) }],
          ["token", { text: "Giá 100đ" }],
          ["message.replace", { text: "Mirra chưa chắc chắn." }],
          ["message.end", { message_id: MESSAGE(9) }],
        ]),
      ),
    });
    const { chat } = await ready(api);

    await chat.send("Giá bao nhiêu?");

    expect(reply(chat).text).toBe("Mirra chưa chắc chắn.");
  });

  it.each(["GUARDRAIL_BLOCKED", "LLM_UNAVAILABLE", "AGENT_STEP_LIMIT"])(
    "ends with the code %s when the stream says so",
    async (code) => {
      const api = fakeAi({
        send: vi.fn(async () =>
          answer([
            ["message.start", { message_id: MESSAGE(9) }],
            ["error", { code, message: "chữ cho người dùng, không dùng" }],
          ]),
        ),
      });
      const { chat } = await ready(api);

      await chat.send("Xin chào");

      expect(reply(chat)).toMatchObject({ pending: false, error: code });
      expect(chat.getState().busy).toBe(false);
    },
  );

  it("ignores events it does not know", async () => {
    const api = fakeAi({
      send: vi.fn(async () =>
        answer([
          ["message.start", { message_id: MESSAGE(9) }],
          ["card.outfit", { type: "outfit", outfit_id: MESSAGE(3), sets: [] }],
          ["something.new", {}],
          ...says("Xong"),
        ]),
      ),
    });
    const { chat } = await ready(api);

    await chat.send("Phối đồ giúp mình");

    expect(reply(chat)).toMatchObject({ text: "Xong", cards: [], error: null });
  });
});

describe("a refused message", () => {
  async function refused(error: unknown) {
    const api = fakeAi();
    const made = await ready(api);
    api.send.mockRejectedValueOnce(error);
    await made.chat.send("Còn size S không?");
    return made;
  }

  it("comes back to the input, with no trace in the conversation", async () => {
    const { chat } = await refused(refusal(422, "VALIDATION_ERROR"));

    expect(chat.getState()).toMatchObject({
      messages: [],
      draft: "Còn size S không?",
      error: "VALIDATION_ERROR",
      busy: false,
      status: "ready",
    });
  });

  it("locks the input when the limit is used up, and remembers it", async () => {
    const reset = new Date(Date.now() + 3_600_000).toISOString();
    const { chat, storage, api } = await refused(
      refusal(429, "CHAT_LIMIT_REACHED", { reset_at: reset }),
    );

    expect(chat.getState().block).toEqual({ kind: "limit", until: reset });
    await chat.send("Một tin nữa");
    expect(api.send).toHaveBeenCalledTimes(1);

    // After a reload the history shows, still locked: nothing is sent to find that out.
    const again = newChat(api, storage).chat;
    again.open(null);
    await vi.waitFor(() => expect(again.getState().status).toBe("ready"));
    expect(again.getState().block).toEqual({ kind: "limit", until: reset });
  });

  it("forgets a limit that is over", async () => {
    const past = new Date(Date.now() - 1000).toISOString();
    const saved = memoryStorage({
      session: "s",
      conversation: MESSAGE(1),
      product: null,
      productName: null,
      limitUntil: past,
      created: Date.now(),
    });

    const { chat } = await ready(fakeAi(), null, saved);

    expect(chat.getState().block).toBeNull();
  });

  it("ends the session when it has expired, and starts a new one on request", async () => {
    const { chat, storage, api } = await refused(refusal(401, "GUEST_SESSION_INVALID"));

    expect(chat.getState().block).toEqual({ kind: "expired" });
    expect(storage.value).toBeNull();

    chat.restart(null);
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));
    expect(api.createSession).toHaveBeenCalledTimes(2);
    expect(chat.getState()).toMatchObject({ block: null, messages: [] });
  });

  it.each(["CONVERSATION_CLOSED", "NOT_FOUND"])("offers a new conversation after %s", async (code) => {
    const { chat, api, storage } = await refused(refusal(409, code));

    expect(chat.getState().block).toEqual({ kind: "closed" });
    chat.restart(null);
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));
    expect(api.createSession).toHaveBeenCalledTimes(1); // the session is still good
    expect(storage.value?.conversation).toBe(MESSAGE(1));
  });

  it("says the chat is switched off", async () => {
    const { chat } = await refused(refusal(503, "FEATURE_DISABLED"));

    expect(chat.getState().block).toEqual({ kind: "disabled" });
  });
});

describe("a lost stream", () => {
  it("is not joined again: the saved answer is loaded instead", async () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    const api = fakeAi({
      send: vi.fn(async () => answer([["message.start", { message_id: MESSAGE(9) }]])),
    });
    const { chat } = await ready(api);
    api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Còn size S không?", cards: null },
      { id: MESSAGE(6), role: "ASSISTANT", content: "Còn bạn nhé.", cards: null },
    ]);

    await chat.send("Còn size S không?");

    expect(api.listMessages).toHaveBeenCalledTimes(1);
    expect(chat.getState().messages.map((entry) => entry.role)).toEqual(["user", "assistant"]);
    expect(reply(chat)).toMatchObject({ text: "Còn bạn nhé.", error: null });
    expect(logged).not.toHaveBeenCalled();
  });

  it("says the answer was cut off when none was saved", async () => {
    const api = fakeAi({
      send: vi.fn(async () => answer([["message.start", { message_id: MESSAGE(9) }]])),
    });
    const { chat } = await ready(api);
    api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Xin chào", cards: null },
    ]);

    await chat.send("Xin chào");

    expect(reply(chat)).toMatchObject({ pending: false, error: INTERRUPTED });
    expect(chat.getState().messages).toHaveLength(2);
  });

  it("gives up on a stream that has gone silent", async () => {
    const api = fakeAi({
      send: vi.fn(async () =>
        answer(
          [
            ["message.start", { message_id: MESSAGE(9) }],
            ["token", { text: "Mirra" }],
          ],
          { last: "hang" },
        ),
      ),
    });
    const made = newChat(api, memoryStorage(), { stallMs: 30 });
    made.chat.open(null);
    await vi.waitFor(() => expect(made.chat.getState().status).toBe("ready"));
    api.listMessages.mockRejectedValue(refusal(503, "INTERNAL_ERROR"));
    vi.spyOn(console, "error").mockImplementation(() => {});

    await made.chat.send("Xin chào");

    // The words that arrived stay; the rest is reported, and the chat is free again.
    expect(reply(made.chat)).toMatchObject({
      text: "Mirra",
      pending: false,
      error: INTERRUPTED,
    });
    expect(made.chat.getState().busy).toBe(false);
  });

  it("treats data that does not fit its event as a lost stream", async () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    const api = fakeAi({
      send: vi.fn(async () => answer([["token", { words: "sai" }]])),
    });
    const { chat } = await ready(api);

    await chat.send("Xin chào");

    expect(logged).toHaveBeenCalled();
    expect(reply(chat).error).toBe(INTERRUPTED);
  });
});

describe("history", () => {
  it("shows the cards of saved answers and skips what it does not show", async () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    const api = fakeAi();
    api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Tìm đầm", cards: null },
      {
        id: MESSAGE(6),
        role: "ASSISTANT",
        content: "Đây nhé",
        cards: [
          { type: "outfit", outfit_id: MESSAGE(3), sets: [] },
          { type: "unknown" },
          { type: "products", items: [{ slug: 1 }] },
          { type: "products", action: "view", items: [] },
        ],
      },
    ]);
    const saved = memoryStorage({
      session: "s",
      conversation: MESSAGE(1),
      product: null,
      productName: null,
      limitUntil: null,
      created: Date.now(),
    });

    const { chat } = await ready(api, null, saved);

    expect((chat.getState().messages[1] as AssistantEntry).cards).toHaveLength(1);
    expect(logged).toHaveBeenCalledTimes(1);
  });
});

describe("leaving", () => {
  it("forgets the conversation and the session, and ignores an answer still on its way", async () => {
    const api = fakeAi({
      send: vi.fn(async () => answer(says("Mirra"), { last: "hang" })),
    });
    const { chat, storage } = await ready(api);

    const sending = chat.send("Xin chào");
    await settle();
    chat.forget();
    await sending;

    expect(storage.value).toBeNull();
    expect(chat.getState()).toMatchObject({ open: false, messages: [], status: "idle" });
  });

  it("closes the panel without losing the conversation", async () => {
    const { chat } = await ready();
    await chat.send("Xin chào");

    chat.close();
    chat.open(null);

    expect(chat.getState()).toMatchObject({ open: true, status: "ready" });
    expect(chat.getState().messages).toHaveLength(2);
  });
});
