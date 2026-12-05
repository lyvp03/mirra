// The live camera try-on (S22, UC33; ADR 0023, plan C10 rules 11–14). ai-service hands out what
// the browser connects with (`provider_session`): Decart's short-lived client token and garment
// picture, or the fake of the development app. The SDK is loaded only when a Decart session
// starts, so no shop page carries it.
import type { ProviderSession } from "./schemas";

export type RealtimeHandlers = {
  /** The camera with the garment on, to show. */
  onRemoteStream(stream: MediaStream): void;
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
export const connectRealtime: RealtimeConnector = (session, camera, handlers) =>
  session.provider === "fake"
    ? connectFake(camera, handlers)
    : connectDecart(session, camera, handlers);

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
