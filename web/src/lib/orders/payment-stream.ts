// Follows `GET /orders/{code}/payment/stream` (B5 6-3, plan C6 section 2) until the payment is
// over. The stream is opened with `fetch` and headers (no token in the address), read with the
// chat's `readSse`, and opened again with a growing pause when it drops before a final state.
import { ApiError } from "@/lib/api/errors";
import { readSse } from "@/lib/chat/sse";

import { paymentEventSchema, type PaymentEvent } from "./schemas";

/** The pauses before opening the stream again: 1, 2, 4, 8, 16 s, then 30 s. */
export const BACKOFF_MS = [1_000, 2_000, 4_000, 8_000, 16_000] as const;
export const BACKOFF_MAX_MS = 30_000;
/** The stream closes `expires_at + 60 s` at the latest (plan C6 rule 12): so do we. */
export const DEADLINE_GRACE_MS = 60_000;

export type StreamEnd =
  /** `PAID`, or the order `CANCELLED`: nothing more will come. */
  | "final"
  /** The deadline and its grace passed without a final state: the detail says the rest. */
  | "deadline"
  /** core-api refused the stream (no such order, a bad token): opening it again cannot help. */
  | "refused"
  | "aborted";

export type FollowOptions = {
  /** Ends the following at once. */
  signal: AbortSignal;
  /** `expires_at` as known before the first event; an event's own `expires_at` replaces it. */
  expiresAt?: string | null;
  /** The refusal, when the end is `refused`. */
  onRefused?: (error: ApiError) => void;
  /** Replaced in tests. */
  sleep?: (ms: number, signal: AbortSignal) => Promise<void>;
  now?: () => number;
};

/** Whether an event ends the payment's story: `PAID`, or the order gone (B5 6-3). */
export function isFinal(event: PaymentEvent): boolean {
  return event.status === "PAID" || event.order_status === "CANCELLED";
}

/** The pause before attempt `attempt` (0-based) at opening the stream again. */
export function backoffMs(attempt: number): number {
  return BACKOFF_MS[attempt] ?? BACKOFF_MAX_MS;
}

function defaultSleep(ms: number, signal: AbortSignal): Promise<void> {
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

/** One `payment.status` frame; anything else (a ping, another event, odd data) is nothing. */
export function readPaymentEvent(frame: { event: string; data: string }): PaymentEvent | null {
  if (frame.event !== "payment.status") return null;
  try {
    return paymentEventSchema.safeParse(JSON.parse(frame.data)).data ?? null;
  } catch {
    return null;
  }
}

/**
 * Opens the stream with `open`, hands every `payment.status` event to `onEvent`, and opens it
 * again (1, 2, 4, 8, 16, 30 s) when it drops, until a final state, the deadline + 60 s, a
 * refusal, or the signal.
 */
export async function followPayment(
  open: (signal: AbortSignal) => Promise<Response>,
  onEvent: (event: PaymentEvent) => void,
  {
    signal,
    expiresAt = null,
    onRefused,
    sleep = defaultSleep,
    now = Date.now,
  }: FollowOptions,
): Promise<StreamEnd> {
  let deadline = expiresAt ? Date.parse(expiresAt) : NaN;
  let attempt = 0;
  for (;;) {
    if (signal.aborted) return "aborted";
    try {
      const response = await open(signal);
      if (!response.body) throw new Error("The stream has no body");
      for await (const frame of readSse(response.body, { signal })) {
        const event = readPaymentEvent(frame);
        if (!event) continue;
        attempt = 0; // the connection works: the next drop starts the pauses over
        if (event.expires_at) deadline = Date.parse(event.expires_at);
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
    if (!Number.isNaN(deadline) && now() > deadline + DEADLINE_GRACE_MS) return "deadline";
    await sleep(backoffMs(attempt), signal);
    attempt++;
  }
}

/** A 4xx other than "too fast": the order is not ours to watch, or does not exist. */
function refused(error: ApiError): boolean {
  return error.status >= 400 && error.status < 500 && error.status !== 429;
}
