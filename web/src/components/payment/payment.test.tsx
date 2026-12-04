// WPAY-02, WPAY-03: the payment screen (S08) against a fake core-api: the QR and the amounts, the
// countdown, the stream that says PAID or CANCELLED, the deadline, a link that failed, the cancel.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { tokenKey } from "@/lib/orders/storage";
import {
  CUSTOMER,
  fakeCore,
  GUEST_ROUTES,
  json,
  problem,
  signedInRoutes,
  type Call,
} from "@/test/core";
import { ORDER_CODE, paymentEvent, paymentOut, sseFrames } from "@/test/orders";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { PaymentScreen } from "./payment-screen";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/checkout/payment",
  useRouter: () => navigation,
}));

const t = vi_.payment;
const o = vi_.orders;
const CODE = ORDER_CODE;
const PAYMENT = `GET /orders/${CODE}/payment`;
const STREAM = `GET /orders/${CODE}/payment/stream`;
const encoder = new TextEncoder();
const headerOf = (call: Call, name: string) => (call.init.headers as Record<string, string>)[name];
/** `expires_at` this far from now. */
const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString();

/**
 * A stream that sends `frames` and then stays open (as core-api's does between events) until the
 * screen lets go; `push` sends more.
 */
function openStream(frames = "") {
  let controller: ReadableStreamDefaultController<Uint8Array> | null = null;
  const pending: string[] = [];
  const route = () =>
    new Response(
      new ReadableStream<Uint8Array>({
        start(c) {
          controller = c;
          if (frames) c.enqueue(encoder.encode(frames));
          for (const text of pending.splice(0)) c.enqueue(encoder.encode(text));
        },
        cancel() {
          controller = null;
        },
      }),
      { status: 200, headers: { "Content-Type": "text/event-stream" } },
    );
  return {
    route,
    push(text: string) {
      if (controller) controller.enqueue(encoder.encode(text));
      else pending.push(text);
    },
  };
}

const clipboard = { writeText: vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined) };

beforeEach(() => {
  Object.defineProperty(navigator, "clipboard", { value: clipboard, configurable: true });
});

afterEach(() => {
  sessionStorage.clear();
  navigation.push.mockReset();
  navigation.replace.mockReset();
  clipboard.writeText.mockClear();
});

/** A guest with the token of this tab, as S07 leaves it. */
function guestScreen(
  routes: Parameters<typeof fakeCore>[0],
  props: Partial<Parameters<typeof PaymentScreen>[0]> = {},
) {
  sessionStorage.setItem(tokenKey(CODE), "guest-token");
  const core = fakeCore({ ...GUEST_ROUTES, ...routes });
  renderApp(<PaymentScreen code={CODE} {...props} />, core);
  return core;
}

const qr = () => screen.findByRole("img", { name: `Mã QR chuyển khoản đơn ${CODE}` });

describe("the payment screen (S08)", () => {
  it("draws the QR, shows the amounts and the account, and copies the content", async () => {
    const stream = openStream();
    const core = guestScreen({
      [PAYMENT]: (call) =>
        headerOf(call, "X-Order-Token") === "guest-token"
          ? json(200, paymentOut(inMinutes(5)))
          : problem(401, "UNAUTHENTICATED"),
      [STREAM]: stream.route,
    });

    const image = await qr();
    expect(image).toHaveAttribute("src", expect.stringMatching(/^data:image\/svg\+xml/));
    expect(screen.getByText("995.000đ")).toBeInTheDocument();
    expect(screen.getByText(CODE)).toBeInTheDocument();
    expect(screen.getByText(`FAKE000${CODE}`)).toBeInTheDocument();
    expect(screen.getByText("MIRRA FAKE")).toBeInTheDocument();
    expect(screen.getByText("970422")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.openPayos })).toHaveAttribute(
      "href",
      `http://localhost:3000/dev/payos/${CODE}`,
    );
    expect(screen.getByText("Thanh toán trong 15 phút kể từ khi đặt, quá hạn đơn tự hủy.")).toBeInTheDocument();
    // The visible timer, and what a screen reader hears of it (whole tens of seconds).
    expect(screen.getByText(/^0[45]:[0-5]\d$/)).toBeInTheDocument();
    expect(screen.getByText(/^Còn [45] phút [0-5]?0 giây để thanh toán$/)).toBeInTheDocument();
    // The stream was opened with the token, never in the address.
    await waitFor(() => expect(core.count(STREAM)).toBeGreaterThan(0));
    const opened = core.calls.find((call) => call.route === STREAM)!;
    expect(headerOf(opened, "X-Order-Token")).toBe("guest-token");
    expect(opened.token).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: t.copyOf }));

    await waitFor(() => expect(clipboard.writeText).toHaveBeenCalledWith(CODE));
    expect(await screen.findByRole("status", { name: "" })).toBeTruthy();
    expect((await screen.findAllByText(t.copied)).length).toBeGreaterThan(0);
    // No "Đổi sang COD" (ADR 0026 D4).
    expect(screen.queryByText(/COD/)).not.toBeInTheDocument();
  });

  it("says when the content could not be copied", async () => {
    clipboard.writeText.mockRejectedValueOnce(new DOMException("denied", "NotAllowedError"));
    const stream = openStream();
    guestScreen({ [PAYMENT]: () => json(200, paymentOut(inMinutes(5))), [STREAM]: stream.route });
    await qr();

    // jsdom has no `execCommand` either: nothing can copy here.
    fireEvent.click(screen.getByRole("button", { name: t.copyOf }));

    expect(await screen.findByText(t.copyFailed)).toBeInTheDocument();
    expect(screen.queryByText(t.copied)).not.toBeInTheDocument();
    expect(screen.getByText(CODE)).toBeInTheDocument(); // still there to copy by hand
  });

  it("goes to S09 when the stream says PAID", async () => {
    const stream = openStream(sseFrames([paymentEvent({ expires_at: inMinutes(5) })]));
    guestScreen({ [PAYMENT]: () => json(200, paymentOut(inMinutes(5))), [STREAM]: stream.route });
    await qr();
    expect(navigation.replace).not.toHaveBeenCalled();

    stream.push(
      sseFrames([
        paymentEvent({
          status: "PAID",
          order_status: "AWAITING_CONFIRMATION",
          paid_at: new Date().toISOString(),
        }),
      ]),
    );

    await waitFor(() =>
      expect(navigation.replace).toHaveBeenCalledWith(`/checkout/success/${CODE}`),
    );
    expect(screen.getByText(t.paid)).toBeInTheDocument();
  });

  it("says so when the order is cancelled, with the way to the order", async () => {
    const stream = openStream();
    sessionStorage.clear(); // a Customer: the session, no token
    const core = fakeCore({
      ...signedInRoutes(),
      [PAYMENT]: () => json(200, paymentOut(inMinutes(5))),
      [STREAM]: stream.route,
    });
    renderApp(<PaymentScreen code={CODE} />, core);
    await qr();

    stream.push(sseFrames([paymentEvent({ order_status: "CANCELLED" })]));

    expect(await screen.findByText(t.cancelled)).toBeInTheDocument();
    expect(screen.queryByText(/sẽ hoàn lại/)).not.toBeInTheDocument(); // unpaid: nothing to refund
    expect(screen.getByRole("link", { name: t.viewOrder })).toHaveAttribute(
      "href",
      `/account/orders/${CODE}`,
    );
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(navigation.replace).not.toHaveBeenCalled();
    expect(core.calls.find((call) => call.route === PAYMENT)?.token).toMatch(/^token-/);
  });

  it("says the money will be refunded when it landed after the order was cancelled", async () => {
    const stream = openStream(
      sseFrames([paymentEvent({ status: "REFUND_REQUIRED", order_status: "CANCELLED" })]),
    );
    guestScreen({
      [PAYMENT]: () => json(200, paymentOut(inMinutes(5), { order_status: "CANCELLED", status: "REFUND_REQUIRED" })),
      [STREAM]: stream.route,
    });

    expect(await screen.findByText(t.cancelled)).toBeInTheDocument();
    expect(screen.getByText("Mirra đã nhận 995.000đ và sẽ hoàn lại cho bạn.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.viewOrder })).toHaveAttribute("href", `/orders/${CODE}`);
    expect(screen.getByRole("link", { name: t.backToShop })).toBeInTheDocument();
  });

  it("past the deadline says the order will cancel itself, and reads it again until it did", async () => {
    let reads = 0;
    const stream = openStream();
    const core = guestScreen(
      {
        [PAYMENT]: () =>
          json(
            200,
            paymentOut(inMinutes(-1), ++reads >= 3 ? { order_status: "CANCELLED" } : {}),
          ),
        [STREAM]: stream.route,
      },
      { pollMs: 50 },
    );

    expect(await screen.findByText(t.expired)).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.viewOrder })).toHaveAttribute("href", `/orders/${CODE}`);

    expect(await screen.findByText(t.cancelled)).toBeInTheDocument();
    expect(core.count(PAYMENT)).toBeGreaterThanOrEqual(3);
    expect(screen.queryByText(t.expired)).not.toBeInTheDocument();
  });

  it("offers to try again and the payOS page when the link could not be made", async () => {
    let reads = 0;
    const stream = openStream();
    guestScreen({
      [PAYMENT]: () =>
        json(
          200,
          ++reads === 1
            ? paymentOut(inMinutes(5), {
                qr_code: null,
                account: null,
                link_error: "PAYMENT_GATEWAY_ERROR",
              })
            : paymentOut(inMinutes(5)),
        ),
      [STREAM]: stream.route,
    });

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(t.linkFailed);
    expect(alert).toHaveTextContent(vi_.errors.PAYMENT_GATEWAY_ERROR);
    expect(screen.getByRole("link", { name: t.openPayos })).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: t.retry }));

    expect(await qr()).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("cancels the order from here, with a reason, and shows it cancelled", async () => {
    let cancelled = false;
    const stream = openStream();
    const core = guestScreen({
      [PAYMENT]: () =>
        json(200, paymentOut(inMinutes(5), cancelled ? { order_status: "CANCELLED" } : {})),
      [STREAM]: stream.route,
      [`POST /orders/${CODE}/cancel`]: (call) => {
        if (headerOf(call, "X-Order-Token") !== "guest-token") return problem(401, "UNAUTHENTICATED");
        cancelled = true;
        return json(204);
      },
    });
    await qr();

    fireEvent.click(screen.getByRole("button", { name: o.cancel.action }));
    const dialog = within(await screen.findByRole("alertdialog", { name: o.cancel.title }));
    fireEvent.click(dialog.getByRole("radio", { name: o.cancel.changedMind }));
    fireEvent.click(dialog.getByRole("button", { name: o.cancel.confirm }));

    expect(await screen.findByText(t.cancelled)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === `POST /orders/${CODE}/cancel`)?.body).toEqual({
      reason: "Đổi ý",
    });
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: o.cancel.action })).not.toBeInTheDocument();
  });

  it("back from payOS, says it is checking until the stream answers", async () => {
    const stream = openStream();
    guestScreen(
      { [PAYMENT]: () => json(200, paymentOut(inMinutes(5))), [STREAM]: stream.route },
      { fromPayos: true },
    );

    await qr();
    expect(screen.getByText(t.checking)).toBeInTheDocument();

    stream.push(sseFrames([paymentEvent({ expires_at: inMinutes(5) })]));

    await waitFor(() => expect(screen.queryByText(t.checking)).not.toBeInTheDocument());
    expect(screen.getByRole("img")).toBeInTheDocument();
  });

  it("treats another customer's order as none", async () => {
    const core = fakeCore({ ...signedInRoutes(), [PAYMENT]: () => problem(404, "NOT_FOUND") });
    renderApp(<PaymentScreen code={CODE} />, core);

    expect(await screen.findByText(t.notFound)).toBeInTheDocument();
    expect(core.count(STREAM)).toBe(0);
  });

  it("asks a guest without the token for the e-mail link, and asks core-api nothing", async () => {
    const core = fakeCore(GUEST_ROUTES);
    renderApp(<PaymentScreen code={CODE} />, core);

    expect(await screen.findByText(t.missingToken)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.viewOrder })).toHaveAttribute("href", `/orders/${CODE}`);
    expect(core.calls.some((call) => call.route.startsWith("GET /orders"))).toBe(false);
  });

  it("says a COD order has nothing to pay here", async () => {
    guestScreen({
      [PAYMENT]: () =>
        json(200, {
          ...paymentOut(null),
          method: "COD",
          qr_code: null,
          checkout_url: null,
          account: null,
          order_status: "AWAITING_CONFIRMATION",
        }),
    });
    expect(await screen.findByText(t.notVietqr)).toBeInTheDocument();
  });

  it("asks nothing for Staff", async () => {
    const core = fakeCore(signedInRoutes({ ...CUSTOMER, role: "STAFF" }));
    renderApp(<PaymentScreen code={CODE} />, core);
    expect(await screen.findByText(o.customersOnly)).toBeInTheDocument();
    expect(core.count(PAYMENT)).toBe(0);
  });
});
