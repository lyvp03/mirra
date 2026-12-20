// WTRY-01: the try-on shapes of ai-service (plan C10 section 2), the routes with their keys and
// bodies, the job follower (C6 pauses, a re-read after a drop), the terms versions and the
// public try-on settings, and the iKawn Mirror connector of the webcam try-on (ADR 0033).
import { afterEach, describe, expect, it, vi } from "vitest";

import { readSettings } from "@/lib/catalog/settings";
import { fakeCore, json, problem } from "@/test/core";
import { doneJob, job, JOB_ID, jobStream, PHOTO_ID, route, SESSION_ID } from "@/test/tryon";

import { createTryOnApi, WEBCAM_OPEN_TIMEOUT_MS } from "./api";
import { hasTerms, TERMS, termsValues } from "./consent";
import type { MirrorClientOptions, MirrorConnectOptions, MirrorSdk } from "./ikawn-sdk";
import { connectIkawn, IKAWN_TICK_MS, type RealtimeHandlers } from "./realtime";
import {
  isFinalJobEvent,
  jobSchema,
  jobToEvent,
  readJobEvent,
  webcamSessionSchema,
  type JobEvent,
} from "./schemas";

const STREAM = route("GET", `/tryon/jobs/${JOB_ID}/stream`);
const READ = route("GET", `/tryon/jobs/${JOB_ID}`);

describe("the try-on shapes", () => {
  it("read a job with the product and size of its items (ADR 0029 D6), or without them", () => {
    const read = jobSchema.parse(doneJob());
    expect(read.items[0]).toMatchObject({ product_name: "Linh Lan Dress", color: "Kem", size: "S" });
    expect(read.result_url).toContain(JOB_ID);
    const older = job({ items: [{ variant_id: "v", product_name: "X", color: "Đen" }] });
    expect(jobSchema.parse(older).items[0].product_id).toBeUndefined();
    expect(jobSchema.safeParse(job({ status: "LATER" })).success).toBe(false);
  });

  it("read the fake and the Decart realtime sessions", () => {
    const base = { id: SESSION_ID, status: "OPEN", max_seconds: 20, used_seconds: null, started_at: "2026-12-05T03:00:00Z" };
    const fake = webcamSessionSchema.parse({
      ...base,
      provider_session: { provider: "fake", model: "fake", token: "token-rt", prompt: "", image_url: null },
    });
    expect(fake.provider_session?.provider).toBe("fake");
    const decart = webcamSessionSchema.parse({
      ...base,
      provider_session: {
        provider: "decart",
        model: "lucy-vton-3.6",
        token: "ek_1",
        expires_at: "2026-12-05T03:02:00Z",
        image_url: "http://minio.test/webcam/x.jpg",
        prompt: "the dress",
      },
    });
    expect(decart.provider_session?.image_url).toContain("webcam");
    const created = { id: "ses_1", session_token: "st_1", api_base_url: "https://api.ikawn.com/v1" };
    const ikawn = webcamSessionSchema.parse({
      ...base,
      provider_session: {
        provider: "ikawn",
        model: "mirror-1",
        token: "st_1",
        expires_at: null,
        image_url: "http://minio.test/webcam/x.jpg",
        prompt: "",
        session: created,
      },
    });
    expect(ikawn.provider_session?.provider).toBe("ikawn");
    expect(ikawn.provider_session?.session).toEqual(created);
    expect(
      webcamSessionSchema.safeParse({ ...base, provider_session: { provider: "other", model: "m", token: "t" } })
        .success,
    ).toBe(false);
  });

  it("read the stream's events and nothing else", () => {
    expect(readJobEvent({ event: "job.status", data: '{"status":"PROCESSING"}' })).toEqual({
      type: "status",
      status: "PROCESSING",
    });
    const completed = readJobEvent({ event: "job.completed", data: JSON.stringify({ job: doneJob() }) });
    expect(completed?.type).toBe("completed");
    expect(readJobEvent({ event: "job.failed", data: '{"status":"FAILED","error_code":"TIMEOUT"}' })).toEqual({
      type: "failed",
      errorCode: "TIMEOUT",
    });
    expect(readJobEvent({ event: "job.status", data: "{oops" })).toBeNull();
    expect(readJobEvent({ event: "message", data: "{}" })).toBeNull();
    expect(jobToEvent(jobSchema.parse(job({ status: "FAILED", error_code: "PROVIDER_ERROR" })))).toEqual({
      type: "failed",
      errorCode: "PROVIDER_ERROR",
    });
    expect(isFinalJobEvent({ type: "status", status: "PENDING" })).toBe(false);
  });
});

describe("the try-on routes", () => {
  it("tell a new job (202) from a result that exists (200), with the click's key", async () => {
    const core = fakeCore({
      [route("POST", "/tryon/jobs")]: (call) =>
        (call.body as { variant_ids: string[] }).variant_ids.length === 2 ? json(200, doneJob()) : json(202, job()),
    });
    const api = createTryOnApi(core.aiClient);
    const body = { kind: "IMAGE" as const, photo_id: PHOTO_ID, variant_ids: ["a"] };

    expect(await api.createJob(body, "key-1")).toMatchObject({ cached: false, job: { status: "PENDING" } });
    const set = await api.createJob({ ...body, kind: "SET_IMAGE", variant_ids: ["a", "b"] }, "key-2");
    expect(set.cached).toBe(true);
    const headers = core.calls.map((call) => (call.init.headers as Record<string, string>)["Idempotency-Key"]);
    expect(headers).toEqual(["key-1", "key-2"]);
  });

  it("send a job once more with the same key after a network error, never after a refusal", async () => {
    let tries = 0;
    const core = fakeCore({
      [route("POST", "/tryon/jobs")]: () => {
        tries++;
        if (tries === 1) throw new TypeError("offline");
        return json(202, job());
      },
      [route("POST", `/tryon/jobs/${JOB_ID}/video`)]: () => problem(429, "QUOTA_EXCEEDED", { reset_at: "x" }),
    });
    const api = createTryOnApi(core.aiClient);
    await api.createJob({ kind: "IMAGE", photo_id: PHOTO_ID, variant_ids: ["a"] }, "same");
    const keys = core.calls.map((call) => (call.init.headers as Record<string, string>)["Idempotency-Key"]);
    expect(keys).toEqual(["same", "same"]);

    await expect(api.createVideo(JOB_ID, "v")).rejects.toMatchObject({ code: "QUOTA_EXCEEDED" });
    expect(core.count(route("POST", `/tryon/jobs/${JOB_ID}/video`))).toBe(1);
  });

  it("upload a photo as multipart, and end a session with keepalive when leaving", async () => {
    const core = fakeCore({
      [route("POST", "/tryon/photos")]: () => json(201, { id: PHOTO_ID, url: "u", created_at: "2026-12-05T00:00:00Z" }),
      [route("POST", `/webcam/sessions/${SESSION_ID}/end`)]: () => json(200, {}),
    });
    const api = createTryOnApi(core.aiClient);
    await api.uploadPhoto(new File(["x"], "me.jpg", { type: "image/jpeg" }));
    expect(core.calls[0].init.body).toBeInstanceOf(FormData);
    expect((core.calls[0].init.body as FormData).get("file")).toBeInstanceOf(File);

    await api.endWebcamSession(SESSION_ID, 12.4, true);
    const end = core.calls[1];
    expect(end.body).toEqual({ used_seconds: 12 });
    expect(end.init.keepalive).toBe(true);
  });

  it("wait for a webcam session as long as a cold GPU may take, other calls 15 s", async () => {
    const timeout = vi.spyOn(AbortSignal, "timeout");
    const core = fakeCore({
      [route("POST", "/webcam/sessions")]: () => problem(502, "REALTIME_PROVIDER_ERROR"),
      [route("POST", "/webcam/warm")]: () => new Response(null, { status: 204 }),
    });
    const api = createTryOnApi(core.aiClient);
    await expect(api.openWebcamSession(["a"])).rejects.toMatchObject({ code: "REALTIME_PROVIDER_ERROR" });
    await api.warmWebcam();
    expect(timeout.mock.calls.map(([ms]) => ms)).toEqual([WEBCAM_OPEN_TIMEOUT_MS, 15_000]);
    expect(WEBCAM_OPEN_TIMEOUT_MS).toBeGreaterThan(120_000); // ai-service waits 120 s for tryon_gpu
    timeout.mockRestore();
  });
});

describe("following a job", () => {
  function follow(routes: Parameters<typeof fakeCore>[0], now = () => 0) {
    const core = fakeCore(routes);
    const events: JobEvent[] = [];
    const sleeps: number[] = [];
    const end = createTryOnApi(core.aiClient).followJob(JOB_ID, (event) => events.push(event), new AbortController().signal, {
      sleep: async (ms) => void sleeps.push(ms),
      now,
    });
    return { end, events, sleeps, core };
  }

  it("hands over the states and stops at the result", async () => {
    const { end, events, sleeps, core } = follow({
      [STREAM]: () =>
        jobStream([
          ["job.status", { status: "PENDING" }],
          ["job.status", { status: "PROCESSING" }],
          ["job.completed", { job: doneJob() }],
        ]),
    });
    expect(await end).toBe("final");
    expect(events.map((event) => event.type)).toEqual(["status", "status", "completed"]);
    expect(sleeps).toEqual([]);
    expect((core.calls[0].init.headers as Record<string, string>).Accept).toBe("text/event-stream");
  });

  it("reads the job again after a drop, and ends when it finished meanwhile", async () => {
    const { end, events, sleeps } = follow({
      [STREAM]: () => jobStream([["job.status", { status: "PROCESSING" }]]),
      [READ]: () => json(200, job({ status: "FAILED", error_code: "TIMEOUT" })),
    });
    expect(await end).toBe("final");
    expect(events.at(-1)).toEqual({ type: "failed", errorCode: "TIMEOUT" });
    expect(sleeps).toEqual([]);
  });

  it("opens the stream again after 1, 2, 4 s while the job is still running", async () => {
    let opened = 0;
    const { end, sleeps } = follow({
      [STREAM]: () => {
        opened++;
        if (opened <= 3) throw new TypeError("dropped");
        return jobStream([["job.completed", { job: doneJob() }]]);
      },
      [READ]: () => json(200, job({ status: "PROCESSING" })),
    });
    expect(await end).toBe("final");
    expect(sleeps).toEqual([1_000, 2_000, 4_000]);
  });

  it("gives up on a job it may not watch, and after its deadline", async () => {
    const refused = follow({ [STREAM]: () => problem(404, "NOT_FOUND") });
    expect(await refused.end).toBe("refused");

    let clock = 0;
    const late = follow(
      {
        [STREAM]: () => {
          clock = 13 * 60_000;
          return jobStream([]);
        },
        [READ]: () => json(200, job({ status: "PROCESSING" })),
      },
      () => clock,
    );
    expect(await late.end).toBe("deadline");
  });
});

describe("the terms and the public settings", () => {
  it("know the texts of 2026-11 and 2026-12 only", () => {
    expect(hasTerms("2026-12")).toBe(true);
    expect(hasTerms("2026-11")).toBe(true);
    expect(hasTerms("2027-01")).toBe(false);
    expect(hasTerms(null)).toBe(false);
    expect(TERMS["2026-12"]).toEqual(expect.arrayContaining(["moderation", "photos", "webcam", "request"]));
  });

  it("read the try-on settings, falling back to B5 7-2 for odd values", () => {
    const read = readSettings({
      "tryon.daily_image_quota": 3,
      "tryon.daily_video_quota": "2",
      "tryon.terms_version": "2026-12",
      "photo.retention_days": 14,
      "webcam.enabled": false,
      "webcam.session_seconds": 30,
      "webcam.daily_sessions": 2,
    }).tryOn;
    expect(read).toEqual({
      webcamEnabled: false,
      dailyImageQuota: 3,
      dailyVideoQuota: 2,
      termsVersion: "2026-12",
      retentionDays: 14,
      webcamSessionSeconds: 30,
      webcamDailySessions: 2,
    });
    expect(termsValues(read)).toEqual({ days: 14, images: 3, videos: 2, sessions: 2, seconds: 30 });
    expect(readSettings({}).tryOn.termsVersion).toBeNull();
  });
});

describe("the iKawn Mirror connector (ADR 0033)", () => {
  const CREATED = {
    id: "ses_1",
    session_token: "st_1",
    api_base_url: "https://api.ikawn.com/v1",
    connection: { transport: "livekit", url: "wss://mirra.livekit.cloud", participant: "mirror" },
  };
  const camera = { getVideoTracks: () => [{}] } as unknown as MediaStream;
  const output = { id: "output" } as unknown as MediaStream;

  function ikawnSession(change: Record<string, unknown> = {}) {
    return webcamSessionSchema.parse({
      id: SESSION_ID,
      status: "OPEN",
      max_seconds: 20,
      started_at: "2026-12-05T03:00:00Z",
      provider_session: {
        provider: "ikawn",
        model: "mirror-1",
        token: "st_1",
        image_url: "http://minio.test/webcam/garment.jpg",
        prompt: "Linh Lan Dress, Kem",
        session: CREATED,
        ...change,
      },
    }).provider_session!;
  }

  /** A stand-in for the SDK module: it remembers the client options and the connect call. */
  function mirror() {
    const seen = {
      client: undefined as MirrorClientOptions | undefined,
      connect: undefined as MirrorConnectOptions | undefined,
    };
    const disconnect = vi.fn(async () => ({ id: "ses_1", status: "ended" }));
    const connect = vi.fn(async (_camera: MediaStream, options: MirrorConnectOptions) => {
      seen.connect = options;
      return { id: "ses_1", set: vi.fn(async () => ({})), disconnect };
    });
    const sdk: MirrorSdk = {
      prepareMirrorRuntime: async () => {},
      createMirrorClient: (options) => {
        seen.client = options;
        return { connect };
      },
    };
    return { seen, connect, disconnect, load: vi.fn(async () => sdk) };
  }

  const picture = new Blob(["jpeg"], { type: "image/jpeg" });
  const garment = (blob: Blob = picture) =>
    vi.fn(async () => ({ ok: true, status: 200, blob: async () => blob }) as unknown as Response);

  function handlers() {
    return {
      onRemoteStream: vi.fn(),
      onTick: vi.fn(),
      onEnded: vi.fn(),
      onError: vi.fn(),
    } satisfies RealtimeHandlers;
  }

  afterEach(() => {
    vi.useRealTimers();
  });

  it("hands iKawn's session back unchanged and sends the garment picture with the prompt", async () => {
    const sdk = mirror();
    const read = garment();
    await connectIkawn(ikawnSession(), camera, handlers(), { load: sdk.load, fetch: read });

    expect(sdk.load).toHaveBeenCalledTimes(1);
    expect(read).toHaveBeenCalledWith("http://minio.test/webcam/garment.jpg");
    expect(await sdk.seen.client!.sessionProvider({ capability: "tryon", queue: true })).toEqual(CREATED);
    expect(sdk.connect.mock.calls[0][0]).toBe(camera);
    expect(sdk.seen.connect).toMatchObject({
      capability: "tryon",
      referenceImage: picture,
      prompt: "Linh Lan Dress, Kem",
    });
  });

  it("leaves the prompt out when there is none and types an untyped picture by its name", async () => {
    const sdk = mirror();
    const untyped = new Blob(["png"]);
    await connectIkawn(
      ikawnSession({ prompt: "", image_url: "http://minio.test/webcam/garment.png?X-Amz-Signature=1" }),
      camera,
      handlers(),
      { load: sdk.load, fetch: garment(untyped) },
    );
    expect(sdk.seen.connect).not.toHaveProperty("prompt");
    expect(sdk.seen.connect!.referenceImage.type).toBe("image/png");
  });

  it("refuses a session without iKawn's answer or a garment picture it cannot read", async () => {
    const sdk = mirror();
    await expect(
      connectIkawn(ikawnSession({ session: null }), camera, handlers(), { load: sdk.load, fetch: garment() }),
    ).rejects.toThrow("Incomplete iKawn session");
    const missing = vi.fn(async () => ({ ok: false, status: 403 }) as unknown as Response);
    await expect(
      connectIkawn(ikawnSession(), camera, handlers(), { load: sdk.load, fetch: missing }),
    ).rejects.toThrow("403");
    expect(sdk.connect).not.toHaveBeenCalled();
  });

  it("ticks only once the output has started, and stop() disconnects and stops the ticks", async () => {
    vi.useFakeTimers();
    const sdk = mirror();
    const on = handlers();
    const connection = await connectIkawn(ikawnSession(), camera, on, { load: sdk.load, fetch: garment() });

    await vi.advanceTimersByTimeAsync(3 * IKAWN_TICK_MS);
    expect(on.onTick).not.toHaveBeenCalled();

    // iKawn opens the stream before it has a picture: the page says when a frame is on screen.
    let shown = () => {};
    on.onRemoteStream.mockReturnValueOnce(new Promise<void>((resolve) => (shown = resolve)));
    sdk.seen.connect!.onRemoteStream(output);
    expect(on.onRemoteStream).toHaveBeenCalledWith(output);
    await vi.advanceTimersByTimeAsync(3 * IKAWN_TICK_MS);
    expect(on.onTick).not.toHaveBeenCalled();

    shown();
    sdk.seen.connect!.onRemoteStream(output); // subscribed again: one ticker only
    await vi.advanceTimersByTimeAsync(2 * IKAWN_TICK_MS);
    expect(on.onTick.mock.calls).toEqual([[1], [2]]);

    connection.stop();
    expect(sdk.disconnect).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(5 * IKAWN_TICK_MS);
    expect(on.onTick).toHaveBeenCalledTimes(2);
    // The SDK's own end answer after stop() is not news to the page.
    sdk.seen.client!.onUsage!({ status: "ended" });
    expect(on.onEnded).not.toHaveBeenCalled();
  });

  it("reports 'Session ended' as the end of the session, once, and stops the ticks", async () => {
    vi.useFakeTimers();
    const sdk = mirror();
    const on = handlers();
    await connectIkawn(ikawnSession(), camera, on, { load: sdk.load, fetch: garment() });
    sdk.seen.connect!.onRemoteStream(output);
    await vi.advanceTimersByTimeAsync(IKAWN_TICK_MS);

    sdk.seen.client!.onError!(new Error("Session ended"));
    sdk.seen.client!.onUsage!({ status: "ended" });
    expect(on.onEnded).toHaveBeenCalledTimes(1);
    expect(on.onError).not.toHaveBeenCalled();
    vi.advanceTimersByTime(3 * IKAWN_TICK_MS);
    expect(on.onTick).toHaveBeenCalledTimes(1);
  });

  it("reads an ended or failed heartbeat as the end of the session", async () => {
    for (const status of ["ended", "failed"]) {
      const sdk = mirror();
      const on = handlers();
      await connectIkawn(ikawnSession(), camera, on, { load: sdk.load, fetch: garment() });
      sdk.seen.client!.onUsage!({ status: "active", seconds: 4 });
      expect(on.onEnded).not.toHaveBeenCalled();
      sdk.seen.client!.onUsage!({ status });
      expect(on.onEnded).toHaveBeenCalledTimes(1);
    }
  });

  it("passes other errors on as errors", async () => {
    const sdk = mirror();
    const on = handlers();
    await connectIkawn(ikawnSession(), camera, on, { load: sdk.load, fetch: garment() });
    const lost = new Error("Session connection lost");
    sdk.seen.client!.onError!(lost);
    expect(on.onError).toHaveBeenCalledWith(lost);
    expect(on.onEnded).not.toHaveBeenCalled();
  });

  it("stops the ticks when the connect fails after the output started", async () => {
    vi.useFakeTimers();
    const sdk = mirror();
    const on = handlers();
    sdk.connect.mockImplementationOnce(async (_camera, options) => {
      options.onRemoteStream(output);
      throw new Error("Unable to start stream");
    });
    await expect(
      connectIkawn(ikawnSession(), camera, on, { load: sdk.load, fetch: garment() }),
    ).rejects.toThrow("Unable to start stream");
    await vi.advanceTimersByTimeAsync(3 * IKAWN_TICK_MS);
    expect(on.onTick).not.toHaveBeenCalled();
  });
});
