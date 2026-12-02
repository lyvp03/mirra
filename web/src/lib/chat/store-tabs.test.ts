// WAOC-01: the guest chat across the tabs of one browser: one session, the tabs in step, and
// one message answered at a time.
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  answer,
  fakeAi,
  gated,
  MESSAGE,
  memoryStorage,
  newChat,
  refusal,
  savedChat,
  says,
  settle,
} from "@/test/chat";

import { SESSION_MS } from "./store";

afterEach(() => vi.restoreAllMocks());

const quick = { settleMs: 0, renewMs: 20, leaseMs: 200 };

async function ready(storage = memoryStorage(), api = fakeAi(), page: string | null = null) {
  const made = newChat(api, storage, quick);
  made.chat.open(page);
  await vi.waitFor(() => expect(made.chat.getState().status).toBe("ready"));
  return { ...made, api };
}

describe("the saved chat", () => {
  it("is dropped once its session has run out, and a new session is taken", async () => {
    const storage = memoryStorage(
      savedChat({ session: "old", created: Date.now() - SESSION_MS - 1000 }),
    );
    const api = fakeAi();

    const { chat } = await ready(storage, api);

    expect(api.listMessages).not.toHaveBeenCalled();
    expect(api.createSession).toHaveBeenCalledTimes(1);
    expect(storage.value?.session).toBe("session-1");
    expect(chat.getState().messages).toEqual([]);
  });

  it("is used while the session is still good", async () => {
    const storage = memoryStorage(savedChat({ created: Date.now() - SESSION_MS + 60_000 }));
    const api = fakeAi();

    await ready(storage, api);

    expect(api.createSession).not.toHaveBeenCalled();
    expect(api.listMessages).toHaveBeenCalledWith("s", MESSAGE(1));
  });

  it("records when the session began", async () => {
    const before = Date.now();

    const { storage } = await ready();

    expect(storage.value?.created).toBeGreaterThanOrEqual(before);
  });
});

describe("another tab changes it", () => {
  it("is followed when it moves to another conversation", async () => {
    const api = fakeAi();
    const { chat, storage } = await ready(memoryStorage(), api);
    api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Hỏi ở thẻ khác", cards: null },
    ]);

    storage.change(savedChat({ session: "session-1", conversation: MESSAGE(2) }));

    await vi.waitFor(() =>
      expect(chat.getState().messages.map((entry) => entry.role)).toEqual(["user"]),
    );
    expect(api.listMessages).toHaveBeenLastCalledWith("session-1", MESSAGE(2));
  });

  it("starts afresh when it is forgotten, as when someone signs in elsewhere", async () => {
    const api = fakeAi();
    const { chat, storage } = await ready(memoryStorage(), api);
    await chat.send("Xin chào");
    expect(chat.getState().messages).toHaveLength(2);

    storage.change(null);

    await vi.waitFor(() => expect(api.createSession).toHaveBeenCalledTimes(2));
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));
    expect(chat.getState().messages).toEqual([]);
  });

  it("waits for the next opening when its panel is closed", async () => {
    const api = fakeAi();
    const { chat, storage } = await ready(memoryStorage(), api);
    chat.close();

    storage.change(null);
    await settle();

    expect(chat.getState()).toMatchObject({ status: "idle", messages: [] });
    expect(api.createSession).toHaveBeenCalledTimes(1);
  });

  it("takes over a message limit that another tab reached", async () => {
    const { chat, storage } = await ready();
    const until = new Date(Date.now() + 3_600_000).toISOString();

    storage.change({ ...storage.value!, limitUntil: until });

    expect(chat.getState().block).toEqual({ kind: "limit", until });
  });

  it("does not take back a conversation another tab opened on its own product page", async () => {
    // This tab shows Florence Skirt; another tab opened an empty conversation on Venus.
    const storage = memoryStorage();
    const { chat, api } = await ready(storage, fakeAi(), "florence-skirt");
    chat.visit("florence-skirt"); // what the widget does on every change of state
    storage.change(
      savedChat({ session: "session-1", conversation: MESSAGE(9), product: "venus-maxi-dress" }),
    );
    await vi.waitFor(() => expect(chat.getState().topic?.slug).toBe("venus-maxi-dress"));
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));

    // The widget calls visit again with the same page: that is no reason to start anew, or the
    // two tabs would replace each other's conversation without end.
    chat.visit("florence-skirt");
    await settle();

    expect(api.createConversation).toHaveBeenCalledTimes(1);
    expect(chat.getState().topic?.slug).toBe("venus-maxi-dress");

    // Going to another page in this tab still follows it.
    chat.visit("bella-skirt");
    await vi.waitFor(() => expect(chat.getState().topic?.slug).toBe("bella-skirt"));
    expect(api.createConversation).toHaveBeenCalledTimes(2);
  });

  it("leaves a conversation alone that is not changed", async () => {
    const api = fakeAi();
    const { storage } = await ready(memoryStorage(), api);

    storage.change({ ...storage.value! });
    await settle();

    expect(api.listMessages).not.toHaveBeenCalled();
    expect(api.createConversation).toHaveBeenCalledTimes(1);
  });

  it("is followed only after the answer on its way has arrived", async () => {
    const api = fakeAi();
    const { chat, storage } = await ready(memoryStorage(), api);
    const held = gated(says("Mirra", " đây"));
    api.send.mockResolvedValueOnce(held.response);
    const sending = chat.send("Xin chào");
    await vi.waitFor(() => expect(chat.getState().busy).toBe(true));

    storage.change(savedChat({ session: "session-1", conversation: MESSAGE(2) }));
    await settle();
    expect(api.listMessages).not.toHaveBeenCalled();
    held.finish();
    await sending;

    await vi.waitFor(() =>
      expect(api.listMessages).toHaveBeenCalledWith("session-1", MESSAGE(2)),
    );
  });
});

describe("one message at a time", () => {
  it("claims the turn while it waits for the answer, keeps it, and gives it back", async () => {
    const api = fakeAi();
    const { chat, storage } = await ready(memoryStorage(), api);
    const held = gated(says("Mirra", " đây"));
    api.send.mockResolvedValueOnce(held.response);

    const sending = chat.send("Xin chào");
    await vi.waitFor(() => expect(storage.turn).not.toBeNull());
    const first = storage.turn!;
    await vi.waitFor(() => expect(storage.turn!.until).toBeGreaterThan(first.until)); // renewed
    held.finish();
    await sending;

    expect(storage.turn).toBeNull();
  });

  it("gives the turn back when the answer fails", async () => {
    const api = fakeAi();
    const { chat, storage } = await ready(memoryStorage(), api);
    api.send.mockRejectedValueOnce(refusal(500, "INTERNAL_ERROR"));

    await chat.send("Xin chào");

    expect(storage.turn).toBeNull();
  });

  it("locks while another tab is answering, and loads what it said when that ends", async () => {
    const api = fakeAi();
    const { chat, storage } = await ready(memoryStorage(), api);

    storage.otherTurn({ tab: "other", until: Date.now() + 60_000 });
    expect(chat.getState().elsewhere).toBe(true);
    await chat.send("Xin chào");
    expect(api.send).not.toHaveBeenCalled();
    expect(chat.getState().messages).toEqual([]);

    api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Hỏi ở thẻ khác", cards: null },
      { id: MESSAGE(6), role: "ASSISTANT", content: "Trả lời ở thẻ khác", cards: null },
    ]);
    storage.otherTurn(null);

    expect(chat.getState().elsewhere).toBe(false);
    await vi.waitFor(() => expect(chat.getState().messages).toHaveLength(2));
    await chat.send("Cảm ơn");
    expect(api.send).toHaveBeenCalledTimes(1);
  });

  it("does not stay locked when the other tab was closed in the middle of its answer", async () => {
    const { chat, storage } = await ready();

    // Nobody renews this turn any more: it only runs out.
    storage.otherTurn({ tab: "other", until: Date.now() + 60 });
    expect(chat.getState().elsewhere).toBe(true);

    await vi.waitFor(() => expect(chat.getState().elsewhere).toBe(false));
  });

  it("stays locked while the other tab keeps renewing its turn", async () => {
    const { chat, storage } = await ready();
    storage.otherTurn({ tab: "other", until: Date.now() + 60 });

    await new Promise((resolve) => setTimeout(resolve, 30));
    storage.otherTurn({ tab: "other", until: Date.now() + 60 });
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(chat.getState().elsewhere).toBe(true);
  });

  it("knows about a turn already running when the chat is opened", async () => {
    const storage = memoryStorage(savedChat());
    storage.turn = { tab: "other", until: Date.now() + 60_000 };
    const made = newChat(fakeAi(), storage, quick);

    made.chat.open(null);

    expect(made.chat.getState().elsewhere).toBe(true);
  });

  it("gives way when another tab took the turn at the same moment", async () => {
    const api = fakeAi();
    const storage = memoryStorage();
    const { chat } = await ready(storage, api);
    storage.rival = true;

    await chat.send("Xin chào");

    expect(api.send).not.toHaveBeenCalled();
    expect(chat.getState()).toMatchObject({
      messages: [],
      draft: "Xin chào",
      busy: false,
      elsewhere: true,
    });
    expect(storage.turn?.tab).toBe("rival"); // that tab's turn is not ours to end
  });

  it("is not blocked by a browser that keeps nothing", async () => {
    const storage = memoryStorage();
    storage.readTurn = () => null;
    storage.writeTurn = () => {};
    const api = fakeAi({ send: vi.fn(async () => answer(says("Chào bạn"))) });
    const { chat } = await ready(storage, api);

    await chat.send("Xin chào");

    expect(api.send).toHaveBeenCalledTimes(1);
  });
});

describe("a conversation that is replaced", () => {
  it("says so when it had messages", async () => {
    const api = fakeAi();
    const { chat } = await ready(memoryStorage(), api, "linh-lan-dress");
    await chat.send("Còn size S không?");
    expect(chat.getState().renewed).toBe(false);

    chat.askAbout("may-silk-dress", { size: true });

    expect(chat.getState().renewed).toBe(true);
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));
    expect(chat.getState()).toMatchObject({ renewed: true, messages: [] });

    await chat.send("Tư vấn size");
    expect(chat.getState().renewed).toBe(false);
  });

  it("says nothing when it was empty, or is the same one", async () => {
    const { chat } = await ready(memoryStorage(), fakeAi(), "linh-lan-dress");

    chat.askAbout("may-silk-dress");
    await vi.waitFor(() => expect(chat.getState().topic?.slug).toBe("may-silk-dress"));
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));

    expect(chat.getState().renewed).toBe(false);
    chat.askAbout("may-silk-dress", { size: true });
    expect(chat.getState().renewed).toBe(false);
  });
});
