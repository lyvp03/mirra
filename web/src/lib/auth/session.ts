/**
 * The session of this tab (B5 2-1): the access token lives in memory only, the refresh token in an
 * HttpOnly cookie that only core-api reads.
 */
import type { ApiClient, RequestOptions } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";

import { createLock, LOCK_NAME, type Lock } from "./lock";
import { tokenSchema, userSchema, type AccessTokenAnswer, type User } from "./schemas";

export type SessionState =
  | { status: "restoring"; user: null }
  | { status: "guest"; user: null }
  | { status: "signedIn"; user: User };

export const RESTORING: SessionState = { status: "restoring", user: null };
const GUEST: SessionState = { status: "guest", user: null };

/** What the tabs tell each other. Only sign-out: acting on it needs no request. */
export type SessionChannel = Pick<BroadcastChannel, "postMessage" | "onmessage">;
export const SIGNED_OUT = "signed-out";

const EARLY_MS = 30_000; // refresh a token this long before it expires (B5 2-1)
const TIMEOUT_MS = 30_000; // nothing may hold the lock for ever

export type Session = {
  getState(): SessionState;
  subscribe(listener: () => void): () => void;
  /** Picks up the session of the refresh cookie. Shared by all callers; never fails. */
  restore(): Promise<void>;
  /** Trades the refresh cookie for a new access token. One request however many callers. */
  refresh(): Promise<void>;
  login(email: string, password: string): Promise<User>;
  logout(): Promise<void>;
  /** Reads the account again (`GET /me`). */
  reload(): Promise<User>;
  /**
   * `POST /me/password` (plan C4 rule 3): core-api ends every session of the account and opens a
   * new one in its answer, which this tab keeps. Runs under the lock: it changes the cookie.
   */
  changePassword(current: string, next: string): Promise<void>;
  /** The client, sending the access token and retrying once after a refresh on 401. */
  authorize(client: ApiClient): ApiClient;
};

export type SessionOptions = {
  lock?: Lock;
  channel?: () => SessionChannel | undefined;
  now?: () => number;
};

/** @param core core-api without a token: the session adds its own. */
export function createSession(core: ApiClient, options: SessionOptions = {}): Session {
  const { lock = createLock(), channel = browserChannel, now = Date.now } = options;
  const listeners = new Set<() => void>();
  let state: SessionState = RESTORING;
  let token: { value: string; staleAt: number } | null = null; // never stored anywhere else
  let refreshing: Promise<void> | null = null;
  let restoring: Promise<void> | null = null;
  let tabs: SessionChannel | undefined;

  function publish(next: SessionState) {
    state = next;
    listeners.forEach((listener) => listener());
  }

  function forget() {
    token = null;
    if (state.status !== "guest") publish(GUEST);
  }

  function connect() {
    if (tabs) return;
    tabs = channel();
    if (tabs) {
      tabs.onmessage = (event: MessageEvent) => {
        if (event.data === SIGNED_OUT) forget();
      };
    }
  }

  /** Takes over a new access token once the account it belongs to is known. */
  async function open(answer: AccessTokenAnswer): Promise<User> {
    const user = await core.request("/me", {
      headers: bearer(answer.access_token),
      schema: userSchema,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    token = { value: answer.access_token, staleAt: now() + answer.expires_in * 1000 - EARLY_MS };
    publish({ status: "signedIn", user });
    return user;
  }

  /** Call only while holding the lock. */
  async function renew(): Promise<void> {
    try {
      const answer = await core.request("/auth/refresh", {
        method: "POST",
        schema: tokenSchema,
        // The rotated cookie should arrive even if the page is left while we wait for it.
        keepalive: true,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      await open(answer);
    } catch (error) {
      if (isSessionOver(error)) forget();
      throw error;
    }
  }

  function refresh(): Promise<void> {
    refreshing ??= lock(renew).finally(() => {
      refreshing = null;
    });
    return refreshing;
  }

  function restore(): Promise<void> {
    connect();
    if (token) return Promise.resolve(); // there is a session already
    restoring ??= refresh().catch((error: unknown) => {
      // A guest is told nothing: having no session is not an error.
      if (!(error instanceof ApiError)) console.error(error);
      // Without a definite answer (offline, server down) a later call tries again.
      if (!isSessionOver(error)) restoring = null;
      forget();
    });
    return restoring;
  }

  function login(email: string, password: string): Promise<User> {
    connect();
    return lock(async () => {
      const answer = await core.request("/auth/login", {
        method: "POST",
        body: { email, password },
        schema: tokenSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      return open(answer);
    });
  }

  async function logout(): Promise<void> {
    connect();
    await lock(async () => {
      const revoke = () =>
        core.request("/auth/logout", {
          method: "POST",
          headers: token ? bearer(token.value) : {},
          signal: AbortSignal.timeout(TIMEOUT_MS),
        });
      try {
        try {
          await revoke();
        } catch (error) {
          if (!isUnauthenticated(error)) throw error;
          await renew(); // core-api wants a valid access token to sign out
          await revoke();
        }
      } catch (error) {
        // Any other failure leaves the cookie in place, so the user is still signed in.
        if (!isSessionOver(error)) throw error;
      }
      forget();
      tabs?.postMessage(SIGNED_OUT);
    });
  }

  function authorize(client: ApiClient): ApiClient {
    return {
      async request<T>(path: string, options: RequestOptions<T> = {}): Promise<T> {
        await restore();
        const owner = state.user?.id;
        const send = () => {
          if (!token) return client.request(path, options);
          // A request made for one account is never sent for another one.
          if (state.user?.id !== owner) throw new ApiError("UNAUTHENTICATED", 401);
          const headers = { ...options.headers, ...bearer(token.value) };
          return client.request(path, { ...options, headers });
        };

        if (token && now() >= token.staleAt) {
          await refresh().catch((error: unknown) => {
            if (!isSessionOver(error)) throw error; // a signed-out caller goes on as a guest
          });
        }
        const sent = token;
        try {
          return await send();
        } catch (error) {
          if (!sent || !isUnauthenticated(error)) throw error;
          // Another call may have refreshed while this one was on its way.
          if (token === sent) await refresh();
          if (!token) throw error;
          return send();
        }
      },
    };
  }

  return {
    getState: () => state,
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    restore,
    refresh,
    login,
    logout,
    async reload() {
      const user = await authorize(core).request("/me", { schema: userSchema });
      if (state.user?.id === user.id) publish({ status: "signedIn", user });
      return user;
    },
    changePassword(current, next) {
      connect();
      return lock(async () => {
        const owner = state.user?.id;
        // Not through `authorize`: its refresh takes the lock this already holds.
        const send = () => {
          if (!token || state.user?.id !== owner) throw new ApiError("UNAUTHENTICATED", 401);
          return core.request("/me/password", {
            method: "POST",
            body: { current_password: current, new_password: next },
            headers: bearer(token.value),
            schema: tokenSchema,
            signal: AbortSignal.timeout(TIMEOUT_MS),
          });
        };
        let answer: AccessTokenAnswer;
        try {
          if (token && now() >= token.staleAt) await renew();
          answer = await send();
        } catch (error) {
          if (!isUnauthenticated(error)) throw error;
          await renew();
          answer = await send();
        }
        await open(answer);
      });
    },
    authorize,
  };
}

function bearer(token: string): Record<string, string> {
  return { Authorization: `Bearer ${token}` };
}

/**
 * The access token was refused, so a refresh may help. Other 401s, such as a wrong current
 * password (`INVALID_CREDENTIALS`), say nothing about the session (plan C4 section 9).
 */
function isUnauthenticated(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401 && error.code === "UNAUTHENTICATED";
}

/** The server's definite answer that there is no session (any more). */
export function isSessionOver(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 401 || error.status === 403);
}

function browserChannel(): SessionChannel | undefined {
  return typeof BroadcastChannel === "undefined" ? undefined : new BroadcastChannel(LOCK_NAME);
}
