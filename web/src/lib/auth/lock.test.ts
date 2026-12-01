// WID-01: the lock shared by the tabs, with and without Web Locks.
import { afterEach, describe, expect, it, vi } from "vitest";

import { createLeaseLock, createLock, type Lock } from "./lock";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** Runs a task in each lock at once and records how they interleaved. */
async function race(locks: Lock[]) {
  const events: string[] = [];
  await Promise.all(
    locks.map((lock, tab) =>
      lock(async () => {
        events.push(`start ${tab}`);
        await new Promise((done) => setTimeout(done, 30));
        events.push(`end ${tab}`);
      }),
    ),
  );
  return events;
}

function expectOneAtATime(events: string[]) {
  expect(events).toHaveLength(4);
  for (let i = 0; i < events.length; i += 2) {
    expect(events[i + 1]).toBe(events[i].replace("start", "end"));
  }
}

describe("createLock", () => {
  it("uses Web Locks where the browser has them", async () => {
    const request = vi.fn(async (_name: string, task: () => Promise<unknown>) => task());
    vi.stubGlobal("navigator", { locks: { request } });

    await expect(createLock("shop")(async () => 7)).resolves.toBe(7);

    expect(request).toHaveBeenCalledWith("shop", expect.any(Function));
  });
});

describe("createLeaseLock", () => {
  it("lets one tab work at a time", async () => {
    expectOneAtATime(await race([createLeaseLock("k", "a"), createLeaseLock("k", "b")]));
    expect(localStorage.getItem("k")).toBeNull();
  });

  it("lets one task work at a time within a tab", async () => {
    const lock = createLeaseLock("k");
    expectOneAtATime(await race([lock, lock]));
  });

  it("is free again after a task failed", async () => {
    const lock = createLeaseLock("k", "a");

    await expect(lock(() => Promise.reject(new Error("boom")))).rejects.toThrow("boom");

    await expect(createLeaseLock("k", "b")(async () => "next")).resolves.toBe("next");
    await expect(lock(async () => "again")).resolves.toBe("again");
  });

  it("takes over the lease of a tab that went away", async () => {
    localStorage.setItem("k", JSON.stringify({ owner: "closed", until: Date.now() - 1 }));

    await expect(createLeaseLock("k")(async () => 1)).resolves.toBe(1);
  });

  it("waits while another tab holds the lease", async () => {
    localStorage.setItem("k", JSON.stringify({ owner: "busy", until: Date.now() + 60_000 }));
    const task = vi.fn(async () => {});

    const waiting = createLeaseLock("k")(task);
    await new Promise((done) => setTimeout(done, 250));
    expect(task).not.toHaveBeenCalled();

    localStorage.removeItem("k");
    await waiting;
    expect(task).toHaveBeenCalledOnce();
  });

  it("still runs the task when storage refuses writes", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });

    await expect(createLeaseLock("k")(async () => 1)).resolves.toBe(1);
  });
});
