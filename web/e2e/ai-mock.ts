// ai-service as the browser tests see it: the chat routes (B5 4-1) of a guest and of a signed-in
// Customer, scripted by a test; the try-on, webcam and trace routes of plan C10 with `mockTryOn`.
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
  /** The address, with its query (`?page=`). */
  url: URL,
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
    calls: [] as {
      route: string;
      session: string | null;
      token: string | null;
      body: unknown;
      /** `Idempotency-Key`, if sent (try-on jobs). */
      key: string | null;
      query: string;
    }[],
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
    const url = new URL(request.url());
    const path = url.pathname.replace(/^.*\/ai\/v1/, "");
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
    const key = (await request.headerValue("idempotency-key")) ?? null;
    ai.calls.push({ route: name, session, token, body, key, query: url.search });
    const handler = ai.routes[name];
    if (!handler) ai.unexpected.push(name);
    const answer = handler ? await handler(body, session, token, url) : problem(404, "NOT_FOUND");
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

// ------------------------------------------------------------------ try-on (plan C10)

export type Ai = Awaited<ReturnType<typeof mockAi>>;

export const PHOTO = "00000000-0000-4000-8000-0000000000a1";
export const JOB = "00000000-0000-4000-8000-0000000000b1";
export const VIDEO = "00000000-0000-4000-8000-0000000000b2";
export const WEBCAM = "00000000-0000-4000-8000-0000000000c1";
export const SNAPSHOT = "00000000-0000-4000-8000-0000000000b3";

type JobItem = { variant_id: string; product_name: string; color: string; product_id: string; size: string };

/**
 * The try-on routes of a verified Customer, with state a test may change: the consent, the
 * saved photos, the quota, the frames each job stream answers. The stream is answered as a body
 * that ends after its frames (as the payment's, `payment.spec.ts`).
 */
export function mockTryOn(ai: Ai, media: string, item: JobItem) {
  const state = {
    terms: "2026-12",
    accepted: false,
    photos: [] as { id: string; url: string; created_at: string }[],
    quota: { image_remaining: 5, video_remaining: 2, reset_at: "2026-12-06T17:00:00Z" },
    /** `null`: the next job answers 202 and its stream completes; a code: refused with it. */
    refuseJob: null as null | { status: number; code: string; extra?: object },
    /** What the stream of a job says; completed by default. */
    jobFrames: null as null | [string, unknown][],
    cached: false,
    webcam: { available: true, has_session_today: true, has_budget: true, session_seconds: 5 },
    history: [] as unknown[],
    ended: [] as unknown[],
  };
  const now = () => new Date().toISOString();
  const job = (change: Record<string, unknown> = {}) => ({
    id: JOB,
    kind: "IMAGE",
    status: "PENDING",
    items: [item],
    photo_id: PHOTO,
    source_job_id: null,
    result_url: null,
    error_code: null,
    created_at: now(),
    completed_at: null,
    ...change,
  });
  const done = (change: Record<string, unknown> = {}) =>
    job({ status: "COMPLETED", result_url: `${media}/results/${String(change.id ?? JOB)}.svg`, completed_at: now(), ...change });

  Object.assign(ai.routes, {
    "GET /tryon/consent": () => ({
      status: 200,
      body: { terms_version: state.terms, accepted: state.accepted, accepted_at: state.accepted ? now() : null },
    }),
    "POST /tryon/consent": (body: unknown) => {
      if ((body as { terms_version?: string }).terms_version !== state.terms) return problem(422, "VALIDATION_ERROR");
      state.accepted = true;
      return { status: 204 };
    },
    "GET /tryon/photos": () => ({ status: 200, body: state.photos }),
    "POST /tryon/photos": () => {
      if (!state.accepted) return problem(403, "CONSENT_REQUIRED");
      if (state.photos.length >= 3) return problem(409, "PHOTO_LIMIT_REACHED");
      const photo = { id: PHOTO, url: `${media}/photos/me.svg`, created_at: now() };
      state.photos = [photo, ...state.photos.filter((p) => p.id !== PHOTO)];
      return { status: 201, body: photo };
    },
    [`DELETE /tryon/photos/${PHOTO}`]: () => {
      state.photos = state.photos.filter((p) => p.id !== PHOTO);
      state.history = [];
      return { status: 204 };
    },
    "GET /tryon/quota": () => ({ status: 200, body: state.quota }),
    "POST /tryon/jobs": (body: unknown) => {
      if (state.refuseJob) return problem(state.refuseJob.status, state.refuseJob.code, state.refuseJob.extra);
      const kind = (body as { kind: string }).kind;
      if (state.cached) return { status: 200, body: done({ kind }) };
      state.quota = { ...state.quota, image_remaining: state.quota.image_remaining - 1 };
      return { status: 202, body: job({ kind }) };
    },
    [`GET /tryon/jobs/${JOB}/stream`]: () => ({
      status: 200,
      events: state.jobFrames ?? [
        ["job.status", { status: "PROCESSING" }],
        ["job.completed", { job: done() }],
      ],
    }),
    [`GET /tryon/jobs/${JOB}`]: () => ({ status: 200, body: done() }),
    [`POST /tryon/jobs/${JOB}/video`]: () => {
      state.quota = { ...state.quota, video_remaining: state.quota.video_remaining - 1 };
      return { status: 202, body: job({ id: VIDEO, kind: "VIDEO", source_job_id: JOB }) };
    },
    [`GET /tryon/jobs/${VIDEO}/stream`]: () => ({
      status: 200,
      events: [["job.completed", { job: done({ id: VIDEO, kind: "VIDEO", source_job_id: JOB }) }]],
    }),
    [`GET /tryon/jobs/${VIDEO}`]: () => ({ status: 200, body: done({ id: VIDEO, kind: "VIDEO" }) }),
    "GET /tryon/history": () => ({
      status: 200,
      body: { items: state.history, page: 1, page_size: 20, total: state.history.length },
    }),
    "GET /webcam/availability": () => ({ status: 200, body: state.webcam }),
    "POST /webcam/sessions": () => ({
      status: 201,
      body: {
        id: WEBCAM,
        status: "OPEN",
        max_seconds: state.webcam.session_seconds,
        used_seconds: null,
        started_at: now(),
        // The development fake (plan C10 section 6): the browser shows its own camera.
        provider_session: { provider: "fake", model: "fake", token: "token-rt", prompt: "", image_url: null },
      },
    }),
    [`POST /webcam/sessions/${WEBCAM}/end`]: (body: unknown) => {
      state.ended.push(body);
      return { status: 200, body: { id: WEBCAM, status: "ENDED", max_seconds: 5, used_seconds: 5, started_at: now() } };
    },
    [`POST /webcam/sessions/${WEBCAM}/snapshots`]: () => ({
      status: 201,
      body: done({ id: SNAPSHOT, kind: "WEBCAM_SNAPSHOT" }),
    }),
  } satisfies Record<string, Handler>);
  return { state, job, done };
}

/** The trace viewer's routes (A12): one conversation and its detail. */
export function mockTraces(ai: Ai, conversation: string, detail: unknown, row: unknown) {
  ai.routes["GET /admin/conversations"] = () => ({
    status: 200,
    body: { items: [row], page: 1, page_size: 20, total: 1 },
  });
  ai.routes[`GET /admin/conversations/${conversation}`] = () => ({ status: 200, body: detail });
}
