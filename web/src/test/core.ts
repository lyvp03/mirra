// A stand-in for core-api: it answers `fetch` and remembers what was asked.
import { vi } from "vitest";

import { createApiClient } from "@/lib/api/client";
import { createSession, type SessionOptions } from "@/lib/auth/session";
import type { User } from "@/lib/auth/schemas";

export const CUSTOMER: User = {
  id: "5f0c1f0e-0000-4000-8000-000000000001",
  email: "thuha.ng@gmail.com",
  full_name: "Nguyễn Thu Hà",
  phone: null,
  role: "CUSTOMER",
  email_verified: false,
};

export type Call = { route: string; token: string | null; body: unknown; init: RequestInit };
type Handler = (call: Call) => Response | Promise<Response>;

export function json(status: number, body?: unknown): Response {
  const text = body === undefined ? null : JSON.stringify(body);
  return new Response(status === 204 ? null : (text ?? "null"), { status });
}

export function problem(status: number, code: string, extra: object = {}): Response {
  return json(status, { code, status, ...extra });
}

export function tokenAnswer(token: string): Response {
  return json(200, { access_token: token, token_type: "Bearer", expires_in: 900 });
}

/**
 * Routes are written like `POST /auth/login`; anything else fails the test. ai-service shares the
 * fetcher through `aiClient`, its routes keep their prefix: `POST /ai/v1/product-drafts`.
 */
export function fakeCore(routes: Record<string, Handler>) {
  const calls: Call[] = [];
  const fetcher = vi.fn<typeof fetch>(async (input, init = {}) => {
    const path = String(input).replace("/api/v1", "");
    const route = `${init.method} ${path}`;
    const headers = (init.headers ?? {}) as Record<string, string>;
    const call: Call = {
      route,
      token: headers.Authorization?.replace("Bearer ", "") ?? null,
      body: typeof init.body === "string" ? JSON.parse(init.body) : undefined,
      init,
    };
    calls.push(call);
    const handler = routes[route];
    if (!handler) throw new Error(`Unexpected request: ${route}`);
    return handler(call);
  });
  const client = createApiClient("/api/v1", fetcher);
  return {
    client,
    aiClient: createApiClient("/ai/v1", fetcher),
    calls,
    routes,
    count: (route: string) => calls.filter((call) => call.route === route).length,
    session: (options: SessionOptions = {}) =>
      createSession(client, { channel: () => undefined, ...options }),
  };
}

/** A browser without a session cookie. */
export const GUEST_ROUTES: Record<string, Handler> = {
  "POST /auth/refresh": () => problem(401, "UNAUTHENTICATED"),
};

/** A browser whose cookie belongs to `user`; every refresh gives a new access token. */
export function signedInRoutes(user: User = CUSTOMER): Record<string, Handler> {
  let issued = 0;
  return {
    "POST /auth/refresh": () => tokenAnswer(`token-${++issued}`),
    "GET /me": () => json(200, user),
  };
}
