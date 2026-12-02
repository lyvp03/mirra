// WAOC-01: what the guest chat keeps in the browser, for all the tabs of it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { savedChat } from "@/test/chat";

import { browserStorage } from "./storage";

beforeEach(() => localStorage.clear());
afterEach(() => vi.restoreAllMocks());

describe("browserStorage", () => {
  it("keeps the chat in localStorage, where every tab sees it, and forgets it", () => {
    const chat = savedChat({ session: "s1" });

    browserStorage.write(chat);

    expect(JSON.parse(localStorage.getItem("mirra.chat")!)).toEqual(chat);
    expect(sessionStorage.getItem("mirra.chat")).toBeNull();
    expect(browserStorage.read()).toEqual(chat);
    browserStorage.write(null);
    expect(localStorage.getItem("mirra.chat")).toBeNull();
    expect(browserStorage.read()).toBeNull();
  });

  it.each(["not json", '{"session":1}', "[]", '{"session":"s"}'])(
    "reads nothing from %s",
    (text) => {
      localStorage.setItem("mirra.chat", text);

      expect(browserStorage.read()).toBeNull();
    },
  );

  it("works when the browser keeps nothing", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("blocked");
    });

    expect(browserStorage.read()).toBeNull();
    expect(browserStorage.readTurn()).toBeNull();
    expect(() => browserStorage.write(savedChat())).not.toThrow();
    expect(() => browserStorage.writeTurn({ tab: "a", until: 1 })).not.toThrow();
  });

  it("keeps the turn apart from the chat", () => {
    browserStorage.writeTurn({ tab: "a", until: 5 });

    expect(browserStorage.readTurn()).toEqual({ tab: "a", until: 5 });
    expect(browserStorage.read()).toBeNull();
    browserStorage.writeTurn(null);
    expect(browserStorage.readTurn()).toBeNull();
    localStorage.setItem("mirra.chat.turn", "[1]");
    expect(browserStorage.readTurn()).toBeNull();
  });

  it("tells of a change another tab made, and only of ours", () => {
    const heard = vi.fn();
    const stop = browserStorage.watch(heard);

    window.dispatchEvent(new StorageEvent("storage", { key: "mirra.chat" }));
    window.dispatchEvent(new StorageEvent("storage", { key: "mirra.chat.turn" }));
    window.dispatchEvent(new StorageEvent("storage", { key: "mirra.columns" }));
    expect(heard.mock.calls).toEqual([["chat"], ["turn"]]);

    // The whole storage cleared, e.g. "clear site data".
    window.dispatchEvent(new StorageEvent("storage", { key: null }));
    expect(heard.mock.calls.slice(2)).toEqual([["chat"], ["turn"]]);

    stop();
    window.dispatchEvent(new StorageEvent("storage", { key: "mirra.chat" }));
    expect(heard).toHaveBeenCalledTimes(4);
  });
});
