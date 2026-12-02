// WID-01: the session lives in memory, is restored once and is refreshed from one place.
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import { CUSTOMER, fakeCore, GUEST_ROUTES, json, problem, signedInRoutes, tokenAnswer } from "@/test/core";

import { createLock } from "./lock";
import { SIGNED_OUT, type SessionChannel } from "./session";

afterEach(() => localStorage.clear());

/** Answers 401 until the request carries `valid`. */
function protectedRoute(valid: () => string) {
  return (call: { token: string | null }) =>
    call.token === valid() ? json(200, { ok: true }) : problem(401, "UNAUTHENTICATED");
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => (resolve = done));
  return { promise, resolve };
}

describe("restore", () => {
  it("asks once however many callers there are, and sends the token afterwards", async () => {
    const core = fakeCore({ ...signedInRoutes(), "GET /orders": () => json(200, []) });
    const session = core.session();
    expect(session.getState().status).toBe("restoring");

    const authorized = session.authorize(core.client);
    await Promise.all([session.restore(), session.restore(), authorized.request("/orders")]);

    expect(core.count("POST /auth/refresh")).toBe(1);
    expect(session.getState()).toEqual({ status: "signedIn", user: CUSTOMER });
    expect(core.calls.at(-1)).toMatchObject({ route: "GET /orders", token: "token-1" });
    expect(core.calls[0].init).toMatchObject({ keepalive: true, credentials: "include" });
  });

  it("makes a visitor without a session a guest, quietly", async () => {
    const log = vi.spyOn(console, "error");
    const core = fakeCore({ ...GUEST_ROUTES, "GET /products": () => json(200, []) });
    const session = core.session();

    await expect(session.restore()).resolves.toBeUndefined();
    await session.authorize(core.client).request("/products");

    expect(session.getState()).toEqual({ status: "guest", user: null });
    expect(core.count("POST /auth/refresh")).toBe(1);
    expect(core.calls.at(-1)?.token).toBeNull();
    expect(log).not.toHaveBeenCalled();
    log.mockRestore();
  });

  it("tries again later when the server could not be asked", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /auth/refresh": () => problem(503, "INTERNAL_ERROR"),
    });
    const session = core.session();
    await session.restore();
    expect(session.getState().status).toBe("guest");

    core.routes["POST /auth/refresh"] = () => tokenAnswer("back");
    await session.restore();

    expect(session.getState().status).toBe("signedIn");
  });
});

describe("an authorized request", () => {
  it("refreshes exactly once for concurrent 401s and sends them all again", async () => {
    let valid = "token-1";
    const core = fakeCore({ ...signedInRoutes(), "GET /orders": protectedRoute(() => valid) });
    const session = core.session();
    await session.restore();
    valid = "token-2"; // the access token expired at the server
    const api = session.authorize(core.client);

    const answers = await Promise.all([1, 2, 3, 4].map(() => api.request("/orders")));

    expect(answers).toEqual(Array(4).fill({ ok: true }));
    expect(core.count("POST /auth/refresh")).toBe(2); // the restore, then one for all four
    expect(core.count("GET /orders")).toBe(8);
  });

  it("does not refresh again for a 401 that arrives after the refresh", async () => {
    const late = deferred<Response>();
    let slowCalls = 0;
    const core = fakeCore({
      ...signedInRoutes(),
      "GET /fast": protectedRoute(() => "token-2"),
      "GET /slow": (call) => (++slowCalls === 1 ? late.promise : json(200, call.token)),
    });
    const session = core.session();
    await session.restore();
    const api = session.authorize(core.client);

    const slow = api.request("/slow");
    await api.request("/fast");
    late.resolve(problem(401, "UNAUTHENTICATED"));

    await expect(slow).resolves.toBe("token-2");
    expect(core.count("POST /auth/refresh")).toBe(2);
  });

  it("gives up after one retry", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "GET /orders": () => problem(401, "UNAUTHENTICATED"),
    });
    const session = core.session();

    await expect(session.authorize(core.client).request("/orders")).rejects.toMatchObject({
      code: "UNAUTHENTICATED",
    });

    expect(core.count("GET /orders")).toBe(2);
    expect(core.count("POST /auth/refresh")).toBe(2);
  });

  it("leaves other failures alone", async () => {
    const core = fakeCore({ ...signedInRoutes(), "GET /orders": () => problem(403, "FORBIDDEN") });
    const session = core.session();

    await expect(session.authorize(core.client).request("/orders")).rejects.toMatchObject({
      code: "FORBIDDEN",
    });

    expect(core.count("POST /auth/refresh")).toBe(1);
    expect(session.getState().status).toBe("signedIn");
  });

  it("does not refresh for a 401 that is not about the session", async () => {
    // A wrong current password answers 401 INVALID_CREDENTIALS (plan C4 section 9).
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /check": () => problem(401, "INVALID_CREDENTIALS"),
    });
    const session = core.session();

    await expect(
      session.authorize(core.client).request("/check", { method: "POST" }),
    ).rejects.toMatchObject({ code: "INVALID_CREDENTIALS" });

    expect(core.count("POST /check")).toBe(1);
    expect(core.count("POST /auth/refresh")).toBe(1);
    expect(session.getState().status).toBe("signedIn");
  });

  it.each([
    [401, "UNAUTHENTICATED"],
    [403, "ACCOUNT_LOCKED"],
  ])("signs out when the refresh answers %i %s", async (status, code) => {
    const core = fakeCore({
      ...signedInRoutes(),
      "GET /orders": () => problem(401, "UNAUTHENTICATED"),
    });
    const session = core.session();
    await session.restore();
    core.routes["POST /auth/refresh"] = () => problem(status, code);

    await expect(session.authorize(core.client).request("/orders")).rejects.toMatchObject({ code });

    expect(session.getState().status).toBe("guest");
    expect(core.count("GET /orders")).toBe(1);
  });

  it("stays signed in when the refresh cannot reach the server", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "GET /orders": () => problem(401, "UNAUTHENTICATED"),
    });
    const session = core.session();
    await session.restore();
    core.routes["POST /auth/refresh"] = () => Promise.reject(new TypeError("offline"));

    await expect(session.authorize(core.client).request("/orders")).rejects.toMatchObject({
      code: "NETWORK_ERROR",
    });

    expect(session.getState().status).toBe("signedIn");
  });

  it("refreshes a token that is about to expire before sending", async () => {
    let time = 0;
    const core = fakeCore({ ...signedInRoutes(), "GET /orders": () => json(200, []) });
    const session = core.session({ now: () => time });
    await session.restore();
    const api = session.authorize(core.client);

    time = 869_000; // 31 s left
    await api.request("/orders");
    expect(core.calls.at(-1)?.token).toBe("token-1");

    time = 871_000; // 29 s left
    await Promise.all([api.request("/orders"), api.request("/orders")]);
    expect(core.calls.at(-1)?.token).toBe("token-2");
    expect(core.count("POST /auth/refresh")).toBe(2);
  });

  it("is never sent again for another account", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /orders": () => problem(401, "UNAUTHENTICATED"),
    });
    const session = core.session();
    await session.restore();
    // Another tab has signed in as someone else: the cookie is theirs now.
    core.routes["GET /me"] = () => json(200, { ...CUSTOMER, id: "someone-else" });

    const call = session.authorize(core.client).request("/orders", { method: "POST" });

    await expect(call).rejects.toBeInstanceOf(ApiError);
    expect(core.count("POST /orders")).toBe(1);
    expect(session.getState().user?.id).toBe("someone-else");
  });
});

describe("login and logout", () => {
  it("keeps the access token out of the browser's storage", async () => {
    const core = fakeCore({
      "POST /auth/login": () => tokenAnswer("secret-token"),
      "GET /me": () => json(200, CUSTOMER),
    });
    const session = core.session();

    await expect(session.login(CUSTOMER.email, "matkhau12")).resolves.toEqual(CUSTOMER);

    expect(core.calls[0].body).toEqual({ email: CUSTOMER.email, password: "matkhau12" });
    expect(core.calls[1].token).toBe("secret-token");
    expect(session.getState().status).toBe("signedIn");
    const kept = JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie]);
    expect(kept).not.toContain("secret-token");
  });

  it("does not spend the cookie again once signed in", async () => {
    const core = fakeCore({
      "POST /auth/login": () => tokenAnswer("t"),
      "GET /me": () => json(200, CUSTOMER),
    });
    const session = core.session();
    await session.login(CUSTOMER.email, "matkhau12");

    await session.restore(); // a refresh here would fail the test: no such route

    expect(core.count("POST /auth/refresh")).toBe(0);
    expect(session.getState().status).toBe("signedIn");
  });

  it("passes on why a sign-in failed", async () => {
    const core = fakeCore({
      "POST /auth/login": () => problem(401, "INVALID_CREDENTIALS", { attempts_remaining: 3 }),
    });
    const session = core.session();

    await expect(session.login("a@b.vn", "wrong")).rejects.toMatchObject({
      code: "INVALID_CREDENTIALS",
      problem: { attempts_remaining: 3 },
    });
    expect(core.count("POST /auth/refresh")).toBe(0);
  });

  function channel() {
    const sent: unknown[] = [];
    const end: SessionChannel = { postMessage: (data) => sent.push(data), onmessage: null };
    return { sent, end, factory: () => end };
  }

  it("signs out with the token and tells the other tabs", async () => {
    const tabs = channel();
    const core = fakeCore({ ...signedInRoutes(), "POST /auth/logout": () => json(204) });
    const session = core.session({ channel: tabs.factory });
    await session.restore();

    await session.logout();

    expect(core.calls.at(-1)).toMatchObject({ route: "POST /auth/logout", token: "token-1" });
    expect(session.getState().status).toBe("guest");
    expect(tabs.sent).toEqual([SIGNED_OUT]);
  });

  it("refreshes first when the access token has expired", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /auth/logout": (call) =>
        call.token === "token-2" ? json(204) : problem(401, "UNAUTHENTICATED"),
    });
    const session = core.session();
    await session.restore();

    await session.logout();

    expect(core.count("POST /auth/logout")).toBe(2);
    expect(session.getState().status).toBe("guest");
  });

  it("counts a session that is already over as signed out", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /auth/logout": () => problem(401, "UNAUTHENTICATED"),
    });
    const session = core.session();
    await session.restore();
    core.routes["POST /auth/refresh"] = () => problem(401, "UNAUTHENTICATED");

    await session.logout();

    expect(session.getState().status).toBe("guest");
  });

  it("stays signed in, and says so, when signing out fails", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /auth/logout": () => problem(500, "INTERNAL_ERROR"),
    });
    const session = core.session();
    await session.restore();

    await expect(session.logout()).rejects.toMatchObject({ code: "INTERNAL_ERROR" });

    expect(session.getState().status).toBe("signedIn");
  });

  it("follows a sign-out of another tab without asking the server", async () => {
    const tabs = channel();
    const core = fakeCore(signedInRoutes());
    const session = core.session({ channel: tabs.factory });
    await session.restore();
    const requests = core.calls.length;

    tabs.end.onmessage?.call({} as BroadcastChannel, new MessageEvent("message", { data: SIGNED_OUT }));

    expect(session.getState().status).toBe("guest");
    expect(core.calls).toHaveLength(requests);
  });
});

describe("changePassword", () => {
  it("keeps the new session that core-api opens in its answer", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /me/password": () => tokenAnswer("after-change"),
      "GET /orders": () => json(200, []),
    });
    const session = core.session();
    await session.restore();

    await session.changePassword("old-password", "new-password");
    await session.authorize(core.client).request("/orders");

    expect(core.calls.find((call) => call.route === "POST /me/password")).toMatchObject({
      token: "token-1",
      body: { current_password: "old-password", new_password: "new-password" },
    });
    expect(core.calls.at(-1)).toMatchObject({ route: "GET /orders", token: "after-change" });
    expect(session.getState().status).toBe("signedIn");
  });

  it("stays signed in after a wrong current password, without refreshing", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /me/password": () => problem(401, "INVALID_CREDENTIALS"),
    });
    const session = core.session();
    await session.restore();

    await expect(session.changePassword("wrong", "new-password")).rejects.toMatchObject({
      code: "INVALID_CREDENTIALS",
    });

    expect(core.count("POST /auth/refresh")).toBe(1);
    expect(session.getState().status).toBe("signedIn");
  });

  it("refreshes once when the access token has run out", async () => {
    let tries = 0;
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /me/password": (call) =>
        ++tries === 1 || call.token !== "token-2"
          ? problem(401, "UNAUTHENTICATED")
          : tokenAnswer("after-change"),
    });
    const session = core.session();
    await session.restore();

    await session.changePassword("old-password", "new-password");

    expect(core.count("POST /me/password")).toBe(2);
    expect(core.count("POST /auth/refresh")).toBe(2);
  });
});

describe("two tabs", () => {
  it("never present the same refresh token twice", async () => {
    // The cookie jar both tabs share, and core-api's rule: a rotated token ends every session.
    let cookie = 1;
    const used = new Set<number>();
    let reused = false;
    const server = () => ({
      "GET /me": () => json(200, CUSTOMER),
      "POST /auth/refresh": async () => {
        const presented = cookie;
        await new Promise((done) => setTimeout(done, 30));
        if (used.has(presented)) {
          reused = true;
          return problem(401, "UNAUTHENTICATED");
        }
        used.add(presented);
        cookie = presented + 1;
        return tokenAnswer(`token-${presented}`);
      },
    });
    // No navigator.locks in jsdom: this runs on the localStorage lease.
    const tabs = [fakeCore(server()), fakeCore(server())].map((core) =>
      core.session({ lock: createLock() }),
    );

    await Promise.all(tabs.map((tab) => tab.restore()));

    expect(reused).toBe(false);
    expect(used).toEqual(new Set([1, 2]));
    expect(tabs.map((tab) => tab.getState().status)).toEqual(["signedIn", "signedIn"]);
  });
});
