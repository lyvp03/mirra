// WPAC-06: the chat of a signed-in Customer: the conversation it carries on with, the action it
// waits to have confirmed, and the outfit sets (plan C4 section 5, ADR 0021).
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ACTION,
  answer,
  CUSTOMER_ID,
  fakeUserAi,
  MESSAGE,
  memoryStorage,
  newChat,
  outfitCard,
  pending,
  refusal,
  result,
  savedChat,
  says,
} from "@/test/chat";

import type { ChatOptions } from "./store";

afterEach(() => vi.restoreAllMocks());

async function ready(
  api = fakeUserAi(),
  storage = memoryStorage(),
  options: ChatOptions = {},
) {
  const made = newChat(api, storage, options);
  made.chat.open(null);
  await vi.waitFor(() => expect(made.chat.getState().status).toBe("ready"));
  return { ...made, api };
}

/** A chat whose first answer asks to confirm adding to the cart. */
async function proposed(api = fakeUserAi(), options: ChatOptions = {}) {
  api.send.mockResolvedValueOnce(
    answer([["message.start", { message_id: MESSAGE(9) }], ["token", { text: "Mirra thêm nhé?" }], pending()]),
  );
  const made = await ready(api, memoryStorage(), options);
  await made.chat.send("Thêm đầm Linh Lan size S vào giỏ");
  return made;
}

const card = (chat: ReturnType<typeof newChat>["chat"]) => chat.getState().actions[0];

describe("opening", () => {
  it("carries on with the account's newest conversation", async () => {
    const api = fakeUserAi({ latestConversation: vi.fn(async () => MESSAGE(2)) });
    api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Chào Mirra", cards: null },
    ]);

    const { chat, storage } = await ready(api);

    expect(api.createConversation).not.toHaveBeenCalled();
    expect(api.listMessages).toHaveBeenCalledWith(CUSTOMER_ID, MESSAGE(2));
    expect(chat.getState().messages).toHaveLength(1);
    expect(storage.value).toMatchObject({ session: CUSTOMER_ID, conversation: MESSAGE(2) });
  });

  it("opens a first conversation, about the page it was opened on", async () => {
    const api = fakeUserAi();
    const { chat } = newChat(api);

    chat.open("linh-lan-dress");
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));

    expect(api.createConversation).toHaveBeenCalledExactlyOnceWith(CUSTOMER_ID, "linh-lan-dress");
  });

  it("offers to try again when the list cannot be read", async () => {
    const api = fakeUserAi({
      latestConversation: vi.fn().mockRejectedValueOnce(refusal(0, "NETWORK_ERROR")),
    });
    const { chat } = newChat(api);

    chat.open(null);
    await vi.waitFor(() => expect(chat.getState().status).toBe("failed"));
    expect(chat.getState().error).toBe("NETWORK_ERROR");

    chat.retry(null);
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));
  });

  it("says a conversation left too long has closed, and opens a new one on request", async () => {
    const api = fakeUserAi({ latestConversation: vi.fn(async () => MESSAGE(2)) });
    api.send.mockRejectedValueOnce(refusal(409, "CONVERSATION_CLOSED"));
    const { chat } = await ready(api);

    await chat.send("Còn ở đó không?");
    expect(chat.getState().block).toEqual({ kind: "closed" });

    chat.restart(null);
    await vi.waitFor(() => expect(chat.getState().status).toBe("ready"));
    expect(api.createConversation).toHaveBeenCalledTimes(1);
  });
});

describe("an action to confirm", () => {
  it("ends the answer with a card that waits, kept in the storage", async () => {
    const { chat, storage } = await proposed();

    expect(chat.getState().busy).toBe(false);
    expect(card(chat)).toMatchObject({
      id: ACTION,
      tool: "add_to_cart",
      summary: "Thêm Linh Lan Dress (Kem, S) x1 vào giỏ",
      status: "pending",
      at: 2, // after the question and the answer
    });
    expect(storage.value?.action).toMatchObject({ id: ACTION, at: 2 });
  });

  it("is confirmed, streams the follow-up and tells the cart", async () => {
    const onActionResult = vi.fn();
    const api = fakeUserAi({
      decide: vi.fn(async () =>
        answer([
          ["message.start", { message_id: MESSAGE(10) }],
          ["tool.start", { tool: "add_to_cart" }],
          ["tool.end", { tool: "add_to_cart", ok: true }],
          result("CONFIRMED", true),
          ...says("Đã thêm vào giỏ.").slice(1),
        ]),
      ),
    });
    const { chat, storage } = await proposed(api, { onActionResult });

    await chat.decide(ACTION, "confirm");

    expect(api.decide).toHaveBeenCalledWith(CUSTOMER_ID, ACTION, "confirm", expect.anything());
    expect(card(chat)).toMatchObject({ status: "confirmed", result: "Thêm Linh Lan Dress vào giỏ" });
    expect(chat.getState().messages.at(-1)).toMatchObject({ text: "Đã thêm vào giỏ.", pending: false });
    expect(onActionResult).toHaveBeenCalledWith(
      "add_to_cart",
      expect.objectContaining({ status: "CONFIRMED", ok: true }),
    );
    expect(storage.value?.action).toBeUndefined();
  });

  it("shows a write core-api refused as failed", async () => {
    const api = fakeUserAi({
      decide: vi.fn(async () =>
        answer([
          result("CONFIRMED", false, "Không thực hiện được: Thêm Linh Lan Dress vào giỏ"),
          ...says("Giỏ đã có 10 chiếc."),
        ]),
      ),
    });
    const { chat } = await proposed(api);

    await chat.decide(ACTION, "confirm");

    expect(card(chat)).toMatchObject({ status: "failed" });
  });

  it("is rejected", async () => {
    const api = fakeUserAi({
      decide: vi.fn(async () => answer([result("REJECTED", false), ...says("Mirra không thêm nữa.")])),
    });
    const onActionResult = vi.fn();
    const { chat } = await proposed(api, { onActionResult });

    await chat.decide(ACTION, "reject");

    expect(api.decide.mock.calls[0][2]).toBe("reject");
    expect(card(chat).status).toBe("rejected");
    expect(onActionResult).not.toHaveBeenCalled();
  });

  it.each([
    ["ACTION_EXPIRED", 409, "expired"],
    ["NOT_FOUND", 404, "expired"],
    ["ACTION_ALREADY_DECIDED", 409, "decided"],
  ])("closes the card when ai-service answers %s", async (code, status, state) => {
    const api = fakeUserAi({ decide: vi.fn().mockRejectedValue(refusal(status, code)) });
    const { chat, storage } = await proposed(api);

    await chat.decide(ACTION, "confirm");

    expect(card(chat).status).toBe(state);
    expect(chat.getState().messages).toHaveLength(2); // no empty answer left behind
    expect(storage.value?.action).toBeUndefined();
  });

  it("can be used again after a failure that may pass", async () => {
    const api = fakeUserAi({ decide: vi.fn().mockRejectedValueOnce(refusal(0, "NETWORK_ERROR")) });
    const { chat } = await proposed(api);

    await chat.decide(ACTION, "confirm");
    expect(card(chat)).toMatchObject({ status: "pending", error: "NETWORK_ERROR" });

    await chat.decide(ACTION, "confirm");
    expect(api.decide).toHaveBeenCalledTimes(2);
  });

  it("is not sent once it has expired", async () => {
    let clock = Date.now();
    const api = fakeUserAi();
    api.send.mockResolvedValueOnce(answer([pending(10)]));
    const { chat } = await ready(api, memoryStorage(), { now: () => clock });
    await chat.send("Thêm vào giỏ");

    clock += 11 * 60_000;
    await chat.decide(ACTION, "confirm");

    expect(api.decide).not.toHaveBeenCalled();
    expect(card(chat).status).toBe("expired");
  });

  it("expires when a new message is sent instead", async () => {
    const { chat, storage } = await proposed();

    await chat.send("Thôi, tìm áo khác giúp mình");

    expect(card(chat)).toMatchObject({ status: "expired", superseded: true });
    expect(storage.value?.action).toBeUndefined();
  });

  it("comes back after a reload until it expires", async () => {
    const storage = memoryStorage(
      savedChat({
        session: CUSTOMER_ID,
        action: {
          id: ACTION,
          tool: "add_to_cart",
          summary: "Thêm vào giỏ",
          expires_at: new Date(Date.now() + 60_000).toISOString(),
          at: 2,
        },
      }),
    );

    const { chat } = await ready(fakeUserAi(), storage);

    expect(card(chat)).toMatchObject({ id: ACTION, status: "pending", at: 2 });
  });

  it("is left out after a reload once it has expired", async () => {
    const storage = memoryStorage(
      savedChat({
        session: CUSTOMER_ID,
        action: {
          id: ACTION,
          tool: "add_to_cart",
          summary: "Thêm vào giỏ",
          expires_at: new Date(Date.now() - 1000).toISOString(),
          at: 2,
        },
      }),
    );

    const { chat } = await ready(fakeUserAi(), storage);

    expect(chat.getState().actions).toEqual([]);
    expect(storage.value?.action).toBeUndefined();
  });

  it("follows another tab that decided it", async () => {
    const { chat, storage } = await proposed();

    storage.change({ ...storage.value!, action: undefined });

    expect(card(chat).status).toBe("decided");
  });
});

describe("outfit cards", () => {
  it("are shown as they arrive and from the history", async () => {
    const api = fakeUserAi();
    api.send.mockResolvedValueOnce(answer([outfitCard({}), ...says("Hai set nhé")]));
    const { chat } = await ready(api);

    await chat.send("Phối đồ đi làm");

    const last = chat.getState().messages.at(-1);
    expect(last?.role === "assistant" && last.cards[0].type).toBe("outfit");
  });
});
