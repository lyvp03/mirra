// Follows `GET /orders/{code}/payment/stream` (B5 6-3, plan C6 section 2) until the payment is
// over, with the shared follower of `lib/sse/follow.ts`.
import type { ApiError } from "@/lib/api/errors";
import { follow, type StreamEnd } from "@/lib/sse/follow";

import { paymentEventSchema, type PaymentEvent } from "./schemas";

export { BACKOFF_MAX_MS, BACKOFF_MS, backoffMs, type StreamEnd } from "@/lib/sse/follow";
/** The stream closes `expires_at + 60 s` at the latest (plan C6 rule 12): so do we. */
export const DEADLINE_GRACE_MS = 60_000;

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
export function followPayment(
  open: (signal: AbortSignal) => Promise<Response>,
  onEvent: (event: PaymentEvent) => void,
  { signal, expiresAt = null, onRefused, sleep, now }: FollowOptions,
): Promise<StreamEnd> {
  return follow({
    open,
    read: readPaymentEvent,
    onEvent,
    isFinal,
    signal,
    deadline: expiresAt ? Date.parse(expiresAt) : NaN,
    graceMs: DEADLINE_GRACE_MS,
    deadlineOf: (event) => (event.expires_at ? Date.parse(event.expires_at) : null),
    onRefused,
    sleep,
    now,
  });
}
