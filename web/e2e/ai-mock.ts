// ai-service as the browser tests see it: the chat routes (B5 4-1) of a guest and of a signed-in
// Customer, scripted by a test.
import type { BrowserContext, Page, Route } from "@playwright/test";

type Answer = {
  status: number;
  body?: unknown;
  /** Instead of a body: events, written as ai-service writes them. */
  events?: [string, unknown][];
  headers?: Record<string, string>;
};
type Handler = (
  body: unknown,
  session: string | null,
  /** The access token of a signed-in caller. */
  token: string | null,
) => Answer | Promise<Answer>;

export const problem = (status: number, code: string, extra: object = {}): Answer => ({
  status,
  body: { code, status, ...extra },
});

export const says = (...words: string[]): [string, unknown][] => [
  ["message.start", { message_id: "m-1" }],
  ...words.map((text): [string, unknown] => ["token", { text }]),
  ["message.end", { message_id: "m-1" }],
];

export const CONVERSATION = "00000000-0000-4000-8000-000000000001";
export const ACTION = "00000000-0000-4000-8000-000000000077";

/** On a context it serves every tab of it, which is how two tabs of one browser are tested. */
export async function mockAi(page: Page | BrowserContext) {
  let sessions = 0;
  const ai = {
    calls: [] as { route: string; session: string | null; token: string | null; body: unknown }[],
    unexpected: [] as string[],
    history: [] as { id: string; role: string; content: string; cards: unknown[] | null }[],
    count: (route: string) => ai.calls.filter((call) => call.route === route).length,
    routes: {} as Record<string, Handler>,
  };
  ai.routes = {
    "POST /chat/guest-sessions": () => ({
      status: 201,
      body: { guest_session_id: `session-${++sessions}` },
    }),
    "POST /chat/conversations": (body) => {
      const slug = (body as { context?: { product_slug?: string } }).context?.product_slug;
      return {
        status: 201,
        body: {
          id: CONVERSATION,
          created_at: "2026-12-02T00:00:00Z",
          page_context: slug ? { product_slug: slug, product_name: "Linh Lan Dress" } : null,
        },
      };
    },
    // A signed-in Customer without a conversation yet.
    "GET /chat/conversations": () => ({ status: 200, body: [] }),
    [`POST /chat/actions/${ACTION}/confirm`]: () => ({
      status: 200,
      events: [
        ["action.result", { action_id: ACTION, status: "CONFIRMED", ok: true, summary: "Đã thêm" }],
        ...says("Mirra đã thêm vào giỏ."),
      ],
    }),
    [`POST /chat/actions/${ACTION}/reject`]: () => ({
      status: 200,
      events: [
        ["action.result", { action_id: ACTION, status: "REJECTED", ok: false, summary: "Hủy" }],
        ...says("Mirra không thêm nữa."),
      ],
    }),
    [`GET /chat/conversations/${CONVERSATION}/messages`]: () => ({
      status: 200,
      body: ai.history,
    }),
    [`POST /chat/conversations/${CONVERSATION}/messages`]: () => ({
      status: 200,
      events: says("Mirra chào bạn."),
    }),
  };

  await page.route("**/ai/v1/**", async (route: Route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/^.*\/ai\/v1/, "");
    const name = `${request.method()} ${path}`;
    // A product draft is multipart (B5 4-1): its body is kept as text, not parsed as JSON.
    const multipart = ((await request.headerValue("content-type")) ?? "").startsWith("multipart/");
    const body: unknown =
      request.method() !== "POST"
        ? undefined
        : multipart
          ? (request.postDataBuffer()?.toString("utf8") ?? null)
          : request.postDataJSON();
    const session = (await request.headerValue("x-guest-session")) ?? null;
    const token = (await request.headerValue("authorization"))?.replace("Bearer ", "") ?? null;
    ai.calls.push({ route: name, session, token, body });
    const handler = ai.routes[name];
    if (!handler) ai.unexpected.push(name);
    const answer = handler ? await handler(body, session, token) : problem(404, "NOT_FOUND");
    if (answer.events) {
      const text = answer.events
        .map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
        .join("");
      await route.fulfill({ status: answer.status, contentType: "text/event-stream", body: text });
      return;
    }
    await route.fulfill({
      status: answer.status,
      contentType: answer.status < 400 ? "application/json" : "application/problem+json",
      headers: answer.headers,
      body: JSON.stringify(answer.body ?? null),
    });
  });
  return ai;
}
