// Follows a server-sent event stream until its story is over (B5 6-1): a payment (plan C6) or a
// try-on job (plan C10 rule 5). The stream is opened with `fetch` and headers (never a token in
// the address), read with `readSse`, and opened again with a growing pause when it drops before
// a final event.
import { ApiError } from "@/lib/api/errors";
import { readSse, type SseFrame } from "@/lib/chat/sse";

/** The pauses before opening the stream again: 1, 2, 4, 8, 16 s, then 30 s. */
export const BACKOFF_MS = [1_000, 2_000, 4_000, 8_000, 16_000] as const;
export const BACKOFF_MAX_MS = 30_000;

export type StreamEnd =
  /** A final event came: nothing more will. */
  | "final"
  /** The deadline and its grace passed without a final event. */
  | "deadline"
  /** The server refused the stream (no such thing, a bad token): opening it again cannot help. */
  | "refused"
  | "aborted";

/** The pause before attempt `attempt` (0-based) at opening the stream again. */
export function backoffMs(attempt: number): number {
  return BACKOFF_MS[attempt] ?? BACKOFF_MAX_MS;
}

export function defaultSleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal.aborted) return resolve();
    const timer = setTimeout(done, ms);
    function done() {
      clearTimeout(timer);
      signal.removeEventListener("abort", done);
      resolve();
    }
    signal.addEventListener("abort", done);
  });
}

export type FollowConfig<E> = {
  /** Opens the stream; a refusal throws its `ApiError`. */
  open: (signal: AbortSignal) => Promise<Response>;
  /** The event of a frame; `null` for anything else (another event, odd data). */
  read: (frame: SseFrame) => E | null;
  onEvent: (event: E) => void;
  isFinal: (event: E) => boolean;
  /** Ends the following at once. */
  signal: AbortSignal;
  /** The moment (ms) after which, plus `graceMs`, the stream is not opened again. */
  deadline?: number;
  graceMs?: number;
  /** An event may move the deadline (a payment's `expires_at`). */
  deadlineOf?: (event: E) => number | null;
  /**
   * Asked after a drop, before the pause: the state as it is now, so a final state reached while
   * the connection was down is not waited for. A failure is just another drop.
   */
  reread?: (signal: AbortSignal) => Promise<E | null>;
  /** The refusal, when the end is `refused`. */
  onRefused?: (error: ApiError) => void;
  /** Replaced in tests. */
  sleep?: (ms: number, signal: AbortSignal) => Promise<void>;
  now?: () => number;
};

/**
 * Opens the stream, hands every event to `onEvent`, and opens it again (1, 2, 4, 8, 16, 30 s)
 * when it drops, until a final event, the deadline + grace, a refusal, or the signal.
 */
export async function follow<E>({
  open,
  read,
  onEvent,
  isFinal,
  signal,
  deadline: initialDeadline = NaN,
  graceMs = 0,
  deadlineOf,
  reread,
  onRefused,
  sleep = defaultSleep,
  now = Date.now,
}: FollowConfig<E>): Promise<StreamEnd> {
  let deadline = initialDeadline;
  let attempt = 0;
  for (;;) {
    if (signal.aborted) return "aborted";
    try {
      const response = await open(signal);
      if (!response.body) throw new Error("The stream has no body");
      for await (const frame of readSse(response.body, { signal })) {
        const event = read(frame);
        if (!event) continue;
        attempt = 0; // the connection works: the next drop starts the pauses over
        deadline = deadlineOf?.(event) ?? deadline;
        onEvent(event);
        if (isFinal(event)) return "final";
      }
    } catch (error) {
      if (signal.aborted) return "aborted";
      if (error instanceof ApiError && refused(error)) {
        onRefused?.(error);
        return "refused";
      }
      // A dropped connection or a server error: opened again below.
    }
    if (signal.aborted) return "aborted";
    if (reread) {
      const event = await reread(signal).catch(() => null);
      if (signal.aborted) return "aborted";
      if (event) {
        onEvent(event);
        if (isFinal(event)) return "final";
      }
    }
    if (!Number.isNaN(deadline) && now() > deadline + graceMs) return "deadline";
    await sleep(backoffMs(attempt), signal);
    attempt++;
  }
}

/** A 4xx other than "too fast": the thing is not ours to watch, or does not exist. */
function refused(error: ApiError): boolean {
  return error.status >= 400 && error.status < 500 && error.status !== 429;
}
