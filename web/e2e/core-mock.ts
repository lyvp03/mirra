// The core API as the browser tests see it. The production build calls it at /api/v1.
import type { BrowserContext, Page, Route } from "@playwright/test";

export const USER = {
  id: "5f0c1f0e-0000-4000-8000-000000000001",
  email: "thuha.ng@gmail.com",
  full_name: "Nguyễn Thu Hà",
  phone: null as string | null,
  role: "CUSTOMER",
  email_verified: false,
};

type Answer = {
  status: number;
  body?: unknown;
  /** A `text/event-stream` body instead of JSON (`GET /orders/{code}/payment/stream`). */
  sse?: string;
};
type Handler = (body: unknown, url?: URL) => Answer | Promise<Answer>;

export const problem = (status: number, code: string, extra: object = {}): Answer => ({
  status,
  body: { code, status, ...extra },
});

/** A stream of `payment.status` frames that then ends (the browser opens it again after 1 s). */
export const stream = (frames: string): Answer => ({ status: 200, sse: frames });

/**
 * A guest until `signedIn` is set (as a successful login does). Change `routes` to script an
 * endpoint; `unexpected` collects requests nobody answers.
 */
export async function mockCore(target: Page | BrowserContext, signedIn = false) {
  let issued = 0;
  const core = {
    signedIn,
    user: { ...USER },
    calls: [] as {
      route: string;
      token: string | null;
      body: unknown;
      /** `Idempotency-Key` (cart merge, orders) and `X-Order-Token` (a guest's order), if sent. */
      key: string | null;
      orderToken: string | null;
      query: string;
    }[],
    unexpected: [] as string[],
    routes: {} as Record<string, Handler>,
    count: (route: string) => core.calls.filter((call) => call.route === route).length,
  };
  const token = (): Answer => ({
    status: 200,
    body: { access_token: `access-${++issued}`, token_type: "Bearer", expires_in: 900 },
  });
  core.routes = {
    "POST /auth/refresh": () => (core.signedIn ? token() : problem(401, "UNAUTHENTICATED")),
    "GET /me": () => ({ status: 200, body: core.user }),
    "POST /auth/login": () => {
      core.signedIn = true;
      return token();
    },
    "POST /auth/logout": () => {
      core.signedIn = false;
      return { status: 204 };
    },
    // The header reads the cart of a signed-in Customer (C4); an empty one unless a test says.
    "GET /cart": () =>
      core.signedIn
        ? { status: 200, body: { items: [], subtotal: 0 } }
        : problem(401, "UNAUTHENTICATED"),
  };

  await target.route("**/api/v1/**", async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace("/api/v1", "");
    const name = `${request.method()} ${path}`;
    const body: unknown = request.postDataJSON();
    const bearer = (await request.headerValue("authorization"))?.replace("Bearer ", "") ?? null;
    core.calls.push({
      route: name,
      token: bearer,
      body,
      key: await request.headerValue("idempotency-key"),
      orderToken: await request.headerValue("x-order-token"),
      query: url.search,
    });
    const handler = core.routes[name];
    if (!handler) core.unexpected.push(name);
    const answer = handler ? await handler(body, url) : problem(404, "NOT_FOUND");
    if (answer.sse !== undefined) {
      await route.fulfill({ status: answer.status, contentType: "text/event-stream", body: answer.sse });
      return;
    }
    await route.fulfill({
      status: answer.status,
      contentType: answer.status < 400 ? "application/json" : "application/problem+json",
      body: answer.status === 204 ? "" : JSON.stringify(answer.body ?? null),
    });
  });
  return core;
}

/**
 * Console and page errors, except the browser's own note about a guest's refused refresh, and
 * about the refusals a test scripts on purpose (`refused`: paths of core-api, like `/me/password`).
 */
export function collectErrors(page: Page, refused: string[] = []): string[] {
  const errors: string[] = [];
  const expected = ["/auth/refresh", ...refused].map((path) => `/api/v1${path}`);
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const url = message.location().url;
    const scripted =
      expected.some((path) => url.endsWith(path)) && /status of 4\d\d/.test(message.text());
    if (!scripted) errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  return errors;
}

export function sidewaysOverflow(page: Page): Promise<number> {
  return page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
}
