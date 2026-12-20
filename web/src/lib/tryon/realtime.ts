// The live camera try-on (S22, UC33; ADR 0023, 0033, 0040, plan C10 rules 11–14). ai-service
// picks the provider and hands out what the browser connects with (`provider_session`): iKawn
// Mirror's scoped session (ADR 0033), Decart's short-lived client token, the WebSocket of Mirra's
// own WearAct service (ADR 0040, `./selfhost`), or the fake of the development app. A provider's SDK is loaded only when one of its sessions
// starts, so no shop page carries it: Decart's from npm, iKawn's from iKawn's own host.
import { loadMirrorSdk, type MirrorSdkLoader } from "./ikawn-sdk";
import type { ProviderSession } from "./schemas";
import { connectSelfhost } from "./selfhost";

export type RealtimeHandlers = {
  /**
   * The camera with the garment on, to show. A returned promise settles once its first frame is
   * on screen: a provider that counts the seconds locally starts counting only then.
   */
  onRemoteStream(stream: MediaStream): void | Promise<void>;
  /** Seconds generated so far; the first one starts the timer (rule 12). */
  onTick(seconds: number): void;
  /** The provider ended the session (time up, a policy, no credits). */
  onEnded(): void;
  onError(error: unknown): void;
};

export type RealtimeConnection = { stop(): void };

export type RealtimeConnector = (
  session: ProviderSession,
  camera: MediaStream,
  handlers: RealtimeHandlers,
) => Promise<RealtimeConnection>;

/** Connects with the client of `session.provider`. */
export const connectRealtime: RealtimeConnector = (session, camera, handlers) => {
  switch (session.provider) {
    case "fake":
      return connectFake(camera, handlers);
    case "ikawn":
      return connectIkawn(session, camera, handlers);
    case "decart":
      return connectDecart(session, camera, handlers);
    case "selfhost":
      return connectSelfhost(session, camera, handlers);
  }
};

async function connectDecart(
  session: ProviderSession,
  camera: MediaStream,
  handlers: RealtimeHandlers,
): Promise<RealtimeConnection> {
  const { createDecartClient, models } = await import("@decartai/sdk");
  const client = createDecartClient({ apiKey: session.token });
  const realtime = await client.realtime.connect(camera, {
    // The model ai-service minted the token for (`lucy-vton-3.6`).
    model: models.realtime(session.model as Parameters<typeof models.realtime>[0]),
    onRemoteStream: handlers.onRemoteStream,
    initialState: {
      ...(session.prompt ? { prompt: { text: session.prompt, enhance: false } } : {}),
      ...(session.image_url ? { image: session.image_url } : {}),
    },
    // One dial: a failure is retried once by the page, with a new session (rule 12).
    retries: 0,
  });
  realtime.on("generationTick", ({ seconds }) => handlers.onTick(seconds));
  realtime.on("sessionEnded", () => handlers.onEnded());
  realtime.on("error", (error) => handlers.onError(error));
  return { stop: () => realtime.disconnect() };
}

/**
 * Loads the client of `provider` before the customer starts, so the start does not wait for the
 * download (iKawn's SDK is 600 kB from its own host). A failed preload stays silent: the connect
 * loads it again and reports the failure.
 */
export function preloadRealtime(
  provider: string | null | undefined,
  load: MirrorSdkLoader = loadMirrorSdk,
): void {
  if (provider === "ikawn") void load().catch(() => {});
}

/** iKawn sends no seconds of its own: the page counts them from the first output frame. */
export const IKAWN_TICK_MS = 1_000;

/** Heartbeat statuses after which iKawn's SDK leaves the session by itself. */
const IKAWN_OVER = new Set(["ended", "failed", "ending", "cleanup_pending"]);

/** The error iKawn's SDK raises once its session is over (time up, credits, a policy). */
const IKAWN_SESSION_ENDED = "Session ended";

export type IkawnDeps = {
  /** The SDK module; tests pass a stand-in. */
  load?: MirrorSdkLoader;
  /** Reads the garment picture; `fetch` by default. */
  fetch?: typeof fetch;
};

/**
 * iKawn Mirror (ADR 0033): ai-service has created the session on the server, so the SDK gets
 * that answer back unchanged; the garment picture goes as a Blob, the prompt only when there is
 * one. The local ticker starts once the output stream has a frame on screen (the track is
 * subscribed before iKawn sends a picture) and stops with the session.
 */
export async function connectIkawn(
  session: ProviderSession,
  camera: MediaStream,
  handlers: RealtimeHandlers,
  { load = loadMirrorSdk, fetch: read = fetch }: IkawnDeps = {},
): Promise<RealtimeConnection> {
  const created = session.session;
  if (!created || !session.image_url) throw new Error("Incomplete iKawn session");
  const [sdk, referenceImage] = await Promise.all([load(), garment(session.image_url, read)]);

  let over = false;
  let seconds = 0;
  let ticker: ReturnType<typeof setInterval> | undefined;
  const startTicking = () => {
    if (over || ticker !== undefined) return;
    ticker = setInterval(() => handlers.onTick(++seconds), IKAWN_TICK_MS);
  };
  const close = () => {
    over = true;
    clearInterval(ticker);
  };
  const ended = () => {
    if (over) return;
    close();
    handlers.onEnded();
  };

  const client = sdk.createMirrorClient({
    sessionProvider: async () => created,
    onUsage: (usage) => {
      if (typeof usage?.status === "string" && IKAWN_OVER.has(usage.status)) ended();
    },
    onError: (error) => {
      if (over) return;
      if (error instanceof Error && error.message === IKAWN_SESSION_ENDED) ended();
      else handlers.onError(error);
    },
  });

  let live: Awaited<ReturnType<typeof client.connect>>;
  try {
    live = await client.connect(camera, {
      capability: "tryon",
      referenceImage,
      ...(session.prompt?.trim() ? { prompt: session.prompt } : {}),
      onRemoteStream: (stream) => {
        if (over) return;
        // A stream without a picture is not session time: nothing ticks, and the page's own
        // limit for the first second ends the attempt.
        void Promise.resolve(handlers.onRemoteStream(stream)).then(startTicking, () => {});
      },
    });
  } catch (error) {
    close();
    throw error;
  }
  return {
    stop: () => {
      close();
      // Ends the session at iKawn (its POST end); the SDK settles its own failures.
      void live.disconnect();
    },
  };
}

/** Image types iKawn takes for the reference picture. */
const IKAWN_IMAGE_TYPES: Record<string, string> = {
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  webp: "image/webp",
  avif: "image/avif",
  gif: "image/gif",
};

/** The garment picture as a Blob; typed from its name when the store sent no image type. */
async function garment(url: string, read: typeof fetch): Promise<Blob> {
  const response = await read(url);
  if (!response.ok) throw new Error(`Garment picture unavailable (${response.status})`);
  const blob = await response.blob();
  if (blob.type.startsWith("image/")) return blob;
  const extension = new URL(url, "http://local").pathname.split(".").pop()?.toLowerCase() ?? "";
  return new Blob([blob], { type: IKAWN_IMAGE_TYPES[extension] ?? "image/jpeg" });
}

/** The development fake: the camera itself, one tick a second. */
export const FAKE_TICK_MS = 1_000;

async function connectFake(
  camera: MediaStream,
  handlers: RealtimeHandlers,
): Promise<RealtimeConnection> {
  handlers.onRemoteStream(camera);
  let seconds = 0;
  const timer = setInterval(() => handlers.onTick(++seconds), FAKE_TICK_MS);
  return { stop: () => clearInterval(timer) };
}
