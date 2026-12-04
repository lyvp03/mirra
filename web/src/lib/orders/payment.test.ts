// WPAY-02 (unit part): the payment shapes of ADR 0026, the stream client that follows
// `GET /orders/{code}/payment/stream` with its pauses, and the routes it is opened with.
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import { fakeCore, json } from "@/test/core";
import {
  ORDER_CODE,
  paymentEvent,
  paymentOut,
  placedOrder,
  sseFrames,
  vietqrStarted,
} from "@/test/orders";

import { createOrdersApi } from "./api";
import {
  backoffMs,
  followPayment,
  isFinal,
  readPaymentEvent,
  type FollowOptions,
} from "./payment-stream";
import { paymentOutSchema, paymentStartedSchema, placedOrderSchema } from "./schemas";

const encoder = new TextEncoder();
const EXPIRES = "2026-12-03T07:35:00Z";

/** A stream body of `text`, closed at the end unless `open` keeps it waiting. */
function body(text: string, open = false): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      if (text) controller.enqueue(encoder.encode(text));
      if (!open) controller.close();
    },
  });
}

const answer = (text: string, open = false) => new Response(body(text, open), { status: 200 });

/** `followPayment` with a sleep that only records, and the events it handed over. */
function follow(
  open: (signal: AbortSignal) => Promise<Response>,
  options: Partial<FollowOptions> = {},
) {
  const controller = new AbortController();
  const sleeps: number[] = [];
  const events: unknown[] = [];
  const end = followPayment(open, (event) => events.push(event), {
    signal: controller.signal,
    sleep: (ms) => {
      sleeps.push(ms);
      return Promise.resolve();
    },
    ...options,
  });
  return { end, sleeps, events, controller };
}

describe("the payment shapes", () => {
  it("accept COD with the link fields null, and a VietQR link", () => {
    expect(paymentStartedSchema.parse(placedOrder().payment)).toMatchObject({
      method: "COD",
      qr_code: null,
      account: null,
      link_error: null,
    });
    const started = paymentStartedSchema.parse(vietqrStarted(EXPIRES));
    expect(started.account).toEqual({
      bin: "970422",
      account_number: `FAKE000${ORDER_CODE}`,
      account_name: "MIRRA FAKE",
    });
    expect(started.expires_at).toBe(EXPIRES);
  });

  it("want every field of ADR 0026, nullable but present", () => {
    const without: Partial<ReturnType<typeof vietqrStarted>> = { ...vietqrStarted(EXPIRES) };
    delete without.qr_code;
    expect(paymentStartedSchema.safeParse(without).success).toBe(false);
    expect(
      placedOrderSchema.safeParse({ ...placedOrder(), payment: { method: "COD", status: "UNPAID", amount: 1 } })
        .success,
    ).toBe(false);
  });

  it("read PaymentOut with its order state and deadline", () => {
    const out = paymentOutSchema.parse(paymentOut(EXPIRES, { link_error: "PAYMENT_GATEWAY_ERROR" }));
    expect(out).toMatchObject({ order_status: "AWAITING_PAYMENT", deadline_minutes: 15, paid_at: null });
    expect(paymentOutSchema.safeParse({ ...out, deadline_minutes: 0 }).success).toBe(false);
  });
});

describe("readPaymentEvent", () => {
  it("reads payment.status frames only, with sound data", () => {
    const event = paymentEvent({ status: "PAID", order_status: "AWAITING_CONFIRMATION" });
    expect(readPaymentEvent({ event: "payment.status", data: JSON.stringify(event) })).toEqual(event);
    expect(readPaymentEvent({ event: "message", data: JSON.stringify(event) })).toBeNull();
    expect(readPaymentEvent({ event: "payment.status", data: "{oops" })).toBeNull();
    expect(readPaymentEvent({ event: "payment.status", data: '{"status":"LATER"}' })).toBeNull();
  });

  it("knows the final states", () => {
    expect(isFinal(paymentEvent())).toBe(false);
    expect(isFinal(paymentEvent({ status: "PAID", order_status: "AWAITING_CONFIRMATION" }))).toBe(true);
    expect(isFinal(paymentEvent({ order_status: "CANCELLED" }))).toBe(true);
    expect(isFinal(paymentEvent({ status: "REFUND_REQUIRED", order_status: "CANCELLED" }))).toBe(true);
  });

  it("pauses 1, 2, 4, 8, 16 s, then 30 s", () => {
    expect([0, 1, 2, 3, 4, 5, 6].map(backoffMs)).toEqual([
      1_000, 2_000, 4_000, 8_000, 16_000, 30_000, 30_000,
    ]);
  });
});

describe("followPayment", () => {
  it("hands over every event and stops at PAID without a pause", async () => {
    const waiting = paymentEvent({ expires_at: EXPIRES });
    const paid = paymentEvent({ status: "PAID", order_status: "AWAITING_CONFIRMATION", paid_at: EXPIRES });
    const open = vi.fn(async () => answer(`: ping\n\n${sseFrames([waiting, paid])}`));

    const { end, sleeps, events } = follow(open);

    expect(await end).toBe("final");
    expect(events).toEqual([waiting, paid]);
    expect(sleeps).toEqual([]);
    expect(open).toHaveBeenCalledTimes(1);
  });

  it("stops when the order is cancelled", async () => {
    const cancelled = paymentEvent({ order_status: "CANCELLED" });
    const { end, events } = follow(async () => answer(sseFrames([cancelled])));
    expect(await end).toBe("final");
    expect(events).toEqual([cancelled]);
  });

  it("opens the stream again after 1, 2, 4, 8, 16, 30, 30 s when it drops", async () => {
    let opened = 0;
    const paid = paymentEvent({ status: "PAID", order_status: "AWAITING_CONFIRMATION" });
    const open = vi.fn(async () => {
      opened++;
      if (opened <= 7) throw new ApiError("NETWORK_ERROR", 0);
      return answer(sseFrames([paid]));
    });

    const { end, sleeps, events } = follow(open);

    expect(await end).toBe("final");
    expect(sleeps).toEqual([1_000, 2_000, 4_000, 8_000, 16_000, 30_000, 30_000]);
    expect(events).toEqual([paid]);
  });

  it("starts the pauses over once an event came through", async () => {
    let opened = 0;
    const waiting = paymentEvent();
    const paid = paymentEvent({ status: "PAID", order_status: "AWAITING_CONFIRMATION" });
    const open = async () => {
      opened++;
      if (opened === 1 || opened === 3) return answer(""); // dropped at once
      if (opened === 2) return answer(sseFrames([waiting])); // one event, then dropped
      return answer(sseFrames([paid]));
    };

    const { end, sleeps, events } = follow(open);

    expect(await end).toBe("final");
    expect(sleeps).toEqual([1_000, 1_000, 2_000]);
    expect(events).toEqual([waiting, paid]);
  });

  it("gives up 60 s after the deadline, which an event may move", async () => {
    const deadline = Date.parse(EXPIRES);
    const now = vi.fn(() => deadline + 61_000);
    const { end, sleeps } = follow(async () => answer(""), { expiresAt: EXPIRES, now });
    expect(await end).toBe("deadline");
    expect(sleeps).toEqual([]);

    // Not yet past the grace: opened again.
    let opened = 0;
    now.mockReturnValue(deadline + 30_000);
    const later = follow(
      async () =>
        ++opened === 1
          ? answer("")
          : answer(sseFrames([paymentEvent({ status: "PAID", order_status: "AWAITING_CONFIRMATION" })])),
      { expiresAt: EXPIRES, now },
    );
    expect(await later.end).toBe("final");
    expect(later.sleeps).toEqual([1_000]);

    // The event's own `expires_at` (a changed setting) replaces the one known at the start.
    const moved = new Date(deadline + 10 * 60_000).toISOString();
    now.mockReturnValue(deadline + 61_000);
    opened = 0;
    const extended = follow(
      async () =>
        ++opened === 1
          ? answer(sseFrames([paymentEvent({ expires_at: moved })]))
          : answer(sseFrames([paymentEvent({ order_status: "CANCELLED" })])),
      { expiresAt: EXPIRES, now },
    );
    expect(await extended.end).toBe("final");
    expect(extended.sleeps).toEqual([1_000]);
  });

  it("stops on a refusal, but tries again after a server error or 'too fast'", async () => {
    const onRefused = vi.fn();
    const refused = follow(
      async () => {
        throw new ApiError("NOT_FOUND", 404);
      },
      { onRefused },
    );
    expect(await refused.end).toBe("refused");
    expect(onRefused).toHaveBeenCalledWith(expect.objectContaining({ code: "NOT_FOUND" }));
    expect(refused.sleeps).toEqual([]);

    let opened = 0;
    const retried = follow(async () => {
      opened++;
      if (opened === 1) throw new ApiError("INTERNAL_ERROR", 503);
      if (opened === 2) throw new ApiError("RATE_LIMITED", 429);
      return answer(sseFrames([paymentEvent({ order_status: "CANCELLED" })]));
    });
    expect(await retried.end).toBe("final");
    expect(retried.sleeps).toEqual([1_000, 2_000]);
  });

  it("stops at once when told to, even while the stream is silent", async () => {
    const { end, controller, events } = follow(async () => answer(": ping\n\n", true));
    await new Promise((resolve) => setTimeout(resolve, 10));
    controller.abort();
    expect(await end).toBe("aborted");
    expect(events).toEqual([]);
  });

  it("ignores pings, other events and odd data", async () => {
    const paid = paymentEvent({ status: "PAID", order_status: "AWAITING_CONFIRMATION" });
    const text =
      ": ping\n\nevent: other\ndata: {}\n\nevent: payment.status\ndata: {oops\n\n" + sseFrames([paid]);
    const { end, events } = follow(async () => answer(text));
    expect(await end).toBe("final");
    expect(events).toEqual([paid]);
  });
});

describe("the payment routes", () => {
  it("reads the payment with the guest's token, and opens the stream with headers only", async () => {
    const core = fakeCore({
      [`GET /orders/${ORDER_CODE}/payment`]: () => json(200, paymentOut(EXPIRES)),
      [`GET /orders/${ORDER_CODE}/payment/stream`]: () =>
        answer(sseFrames([paymentEvent({ status: "PAID", order_status: "AWAITING_CONFIRMATION" })])),
    });
    const api = createOrdersApi(core.client);

    const payment = await api.getPayment(ORDER_CODE, "guest-token");
    expect(payment.qr_code).toContain(ORDER_CODE);
    const read = core.calls.find((call) => call.route === `GET /orders/${ORDER_CODE}/payment`)!;
    expect((read.init.headers as Record<string, string>)["X-Order-Token"]).toBe("guest-token");

    const events: unknown[] = [];
    const end = await api.openPaymentStream(
      ORDER_CODE,
      "guest-token",
      (event) => events.push(event),
      new AbortController().signal,
    );
    expect(end).toBe("final");
    expect(events).toHaveLength(1);
    const opened = core.calls.find((call) => call.route === `GET /orders/${ORDER_CODE}/payment/stream`)!;
    const headers = opened.init.headers as Record<string, string>;
    expect(headers["X-Order-Token"]).toBe("guest-token");
    expect(headers.Accept).toBe("text/event-stream");
    expect(opened.init.method).toBe("GET");
  });

  it("sends no token header for a Customer", async () => {
    const core = fakeCore({
      [`GET /orders/${ORDER_CODE}/payment`]: () => json(200, paymentOut(EXPIRES)),
    });
    await createOrdersApi(core.client).getPayment(ORDER_CODE, null);
    expect((core.calls[0].init.headers as Record<string, string>)["X-Order-Token"]).toBeUndefined();
  });
});
