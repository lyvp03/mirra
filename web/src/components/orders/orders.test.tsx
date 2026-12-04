// WORD-04, WORD-05, WORD-06: the order placed (S09), my orders (S17), the detail with its cancel
// (S18) and the guest's tracking (S10), against a fake core-api. WPAY-04: what they say of a
// VietQR payment.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { placedKey, rememberPlaced, tokenKey } from "@/lib/orders/storage";
import {
  CUSTOMER,
  fakeCore,
  GUEST_ROUTES,
  json,
  problem,
  signedInRoutes,
  type Call,
} from "@/test/core";
import {
  orderDetail,
  orderPage,
  orderSummary,
  placedOrder,
  vietqrStarted,
} from "@/test/orders";
import { renderApp } from "@/test/render";
import { watchScrolling } from "@/test/scroll";

import vi_ from "../../../messages/vi.json";
import { GuestTracking } from "./guest-tracking";
import { listHref, OrderList } from "./order-list";
import { OrderPlaced } from "./order-placed";
import { OrderScreen } from "./order-screen";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/account/orders",
  useRouter: () => navigation,
}));

watchScrolling();

const t = vi_.orders;
const CODE = "2612030007";
/** The shop's time zone, the user's language, as `useOrderDate` formats it. */
const dateOf = (iso: string) =>
  new Intl.DateTimeFormat("vi", {
    dateStyle: "short",
    timeStyle: "short",
    timeZone: "Asia/Ho_Chi_Minh",
  }).format(new Date(iso));
const headerOf = (call: Call, name: string) => (call.init.headers as Record<string, string>)[name];

afterEach(() => {
  sessionStorage.clear();
  navigation.push.mockReset();
  navigation.replace.mockReset();
});

describe("the order placed (S09)", () => {
  it("shows the answer kept in the tab and leads a guest to the tracking page", async () => {
    rememberPlaced(placedOrder({ order_token: "guest-token" }));
    renderApp(<OrderPlaced code={CODE} />, fakeCore(GUEST_ROUTES));

    expect(await screen.findByRole("heading", { name: t.placed.title })).toBeInTheDocument();
    expect(screen.getByText(CODE)).toBeInTheDocument();
    expect(screen.getByText("995.000đ")).toBeInTheDocument();
    expect(
      screen.getByText("Thanh toán khi nhận hàng — bạn trả 995.000đ cho shipper khi nhận."),
    ).toBeInTheDocument();
    expect(await screen.findByText(t.placed.guestHint)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.placed.viewOrder })).toHaveAttribute(
      "href",
      `/orders/${CODE}`,
    );
    expect(screen.getByRole("link", { name: t.placed.continue })).toHaveAttribute(
      "href",
      "/products",
    );
  });

  it("leads a Customer to the order in the account", async () => {
    rememberPlaced(placedOrder());
    renderApp(<OrderPlaced code={CODE} />, fakeCore(signedInRoutes()));

    expect(await screen.findByRole("link", { name: t.placed.myOrders })).toHaveAttribute(
      "href",
      `/account/orders/${CODE}`,
    );
    expect(screen.queryByText(t.placed.guestHint)).not.toBeInTheDocument();
  });

  /** The kept answer of a VietQR order, as `POST /orders` gave it: unpaid. */
  const vietqrPlaced = (token: string | null = "guest-token") =>
    placedOrder({
      order: { ...placedOrder().order, status: "AWAITING_PAYMENT" },
      payment: vietqrStarted("2026-12-03T07:35:00Z"),
      order_token: token,
    });

  it("reads a VietQR order again and says it is paid (WPAY-04)", async () => {
    rememberPlaced(vietqrPlaced());
    const core = fakeCore({
      ...GUEST_ROUTES,
      [`GET /orders/${CODE}`]: (call: Call) =>
        headerOf(call, "X-Order-Token") === "guest-token"
          ? json(
              200,
              orderDetail({
                status: "AWAITING_CONFIRMATION",
                payment: { method: "VIETQR", status: "PAID", amount: 995_000, paid_at: "2026-12-03T07:22:00Z" },
              }),
            )
          : problem(401, "UNAUTHENTICATED"),
    });
    renderApp(<OrderPlaced code={CODE} />, core);

    expect(await screen.findByText("Đã thanh toán 995.000đ qua VietQR.")).toBeInTheDocument();
    expect(screen.queryByText(/Thanh toán khi nhận hàng/)).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: t.placed.payNow })).not.toBeInTheDocument();
  });

  it("offers to pay a VietQR order that still waits", async () => {
    rememberPlaced(vietqrPlaced(null));
    const core = fakeCore({
      ...signedInRoutes(),
      [`GET /orders/${CODE}`]: () =>
        json(
          200,
          orderDetail({
            status: "AWAITING_PAYMENT",
            payment: { method: "VIETQR", status: "UNPAID", amount: 995_000, paid_at: null },
          }),
        ),
    });
    renderApp(<OrderPlaced code={CODE} />, core);

    expect(await screen.findByText(t.placed.vietqrUnpaid)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.placed.payNow })).toHaveAttribute(
      "href",
      `/checkout/payment/${CODE}`,
    );
    // Asked with the session, no token.
    await waitFor(() => expect(core.count(`GET /orders/${CODE}`)).toBe(1));
    expect(core.calls.find((call) => call.route === `GET /orders/${CODE}`)?.token).toMatch(/^token-/);
    expect(headerOf(core.calls.find((call) => call.route === `GET /orders/${CODE}`)!, "X-Order-Token")).toBeUndefined();
  });

  it("still shows the code when the tab kept nothing", async () => {
    renderApp(<OrderPlaced code={CODE} />, fakeCore(GUEST_ROUTES));

    expect(await screen.findByText(t.placed.missing)).toBeInTheDocument();
    expect(screen.getByText(CODE)).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole("link", { name: t.placed.continue })).toBeInTheDocument(),
    );
    expect(screen.queryByRole("link", { name: t.placed.viewOrder })).not.toBeInTheDocument();
  });
});

describe("my orders (S17)", () => {
  it("lists the orders newest first with their state, and asks by tab and page", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "GET /orders?page=1": () =>
        json(
          200,
          orderPage(
            [
              orderSummary({ status: "SHIPPING", tracking_no: "GHN123", item_count: 2, total: 1_640_000 }),
              orderSummary({ id: "o-2", code: "2612020001", status: "CANCELLED" }),
            ],
            1,
            10,
            25,
          ),
        ),
    });
    renderApp(<OrderList status={undefined} page={1} />, core);

    const list = within(await screen.findByRole("list", { name: t.list }));
    const cards = list.getAllByRole("article");
    expect(cards).toHaveLength(2);
    expect(within(cards[0]).getByText("Đơn #2612030007")).toBeInTheDocument();
    expect(within(cards[0]).getByText("Đang giao")).toBeInTheDocument();
    expect(within(cards[0]).getByText("COD · Chưa thanh toán")).toBeInTheDocument();
    expect(within(cards[0]).getByText("Mã vận đơn: GHN123")).toBeInTheDocument();
    expect(within(cards[0]).getByText(/2 sản phẩm/)).toBeInTheDocument();
    expect(within(cards[0]).getByText("1.640.000đ")).toBeInTheDocument();
    expect(within(cards[0]).getByRole("link", { name: "Xem chi tiết đơn 2612030007" })).toHaveAttribute(
      "href",
      `/account/orders/${CODE}`,
    );
    expect(within(cards[0]).getByText(/Đặt lúc/)).toHaveTextContent(
      `Đặt lúc ${dateOf("2026-12-03T07:20:00Z")}`,
    );

    const tabs = within(screen.getByRole("navigation", { name: t.tabs }));
    expect(tabs.getByRole("link", { name: t.all })).toHaveAttribute("aria-current", "page");
    expect(tabs.getAllByRole("link")).toHaveLength(9);
    expect(tabs.getByRole("link", { name: "Đã giao" })).toHaveAttribute(
      "href",
      "/account/orders?status=DELIVERED",
    );

    const pages = within(screen.getByRole("navigation", { name: t.pagination }));
    expect(pages.getByText("Trang 1/3")).toBeInTheDocument();
    expect(pages.getByRole("link", { name: t.next })).toHaveAttribute("href", "/account/orders?page=2");
    expect(pages.queryByRole("link", { name: t.previous })).not.toBeInTheDocument();
  });

  it("offers to pay a VietQR order that waits (WPAY-04)", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "GET /orders?page=1": () =>
        json(
          200,
          orderPage([
            orderSummary({ status: "AWAITING_PAYMENT", payment: { method: "VIETQR", status: "UNPAID" } }),
            orderSummary({
              id: "o-2",
              code: "2612020001",
              status: "AWAITING_CONFIRMATION",
              payment: { method: "VIETQR", status: "PAID" },
            }),
          ]),
        ),
    });
    renderApp(<OrderList status={undefined} page={1} />, core);

    const list = within(await screen.findByRole("list", { name: t.list }));
    const [waiting, paid] = list.getAllByRole("article");
    expect(within(waiting).getByText("VietQR · Chưa thanh toán")).toBeInTheDocument();
    expect(within(waiting).getByRole("link", { name: `Thanh toán đơn ${CODE}` })).toHaveAttribute(
      "href",
      `/checkout/payment/${CODE}`,
    );
    expect(within(paid).getByText("VietQR · Đã thanh toán")).toBeInTheDocument();
    expect(within(paid).queryByRole("link", { name: /Thanh toán đơn/ })).not.toBeInTheDocument();
  });

  it("asks for the tab's status and says when it is empty", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "GET /orders?page=2&status=DELIVERED": () => json(200, orderPage([], 2, 10, 0)),
    });
    renderApp(<OrderList status="DELIVERED" page={2} />, core);

    expect(await screen.findByText(t.emptyFiltered)).toBeInTheDocument();
    expect(
      within(screen.getByRole("navigation", { name: t.tabs })).getByRole("link", { name: "Đã giao" }),
    ).toHaveAttribute("aria-current", "page");
    expect(listHref("DELIVERED", 3)).toBe("/account/orders?status=DELIVERED&page=3");
  });

  it("invites a customer without orders to browse", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "GET /orders?page=1": () => json(200, orderPage([])),
    });
    renderApp(<OrderList status={undefined} page={1} />, core);

    expect(await screen.findByText(t.empty)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.browse })).toHaveAttribute("href", "/products");
  });

  it("asks nothing for Staff", async () => {
    const core = fakeCore(signedInRoutes({ ...CUSTOMER, role: "STAFF" }));
    renderApp(<OrderList status={undefined} page={1} />, core);

    expect(await screen.findByText(t.customersOnly)).toBeInTheDocument();
    expect(core.calls.some((call) => call.route.startsWith("GET /orders"))).toBe(false);
  });
});

describe("the order detail (S18)", () => {
  function show(detail = orderDetail(), routes: Parameters<typeof fakeCore>[0] = {}) {
    let current = detail;
    const core = fakeCore({
      ...signedInRoutes(),
      [`GET /orders/${CODE}`]: () => json(200, current),
      ...routes,
    });
    renderApp(<OrderScreen code={CODE} />, core);
    return { core, set: (next: typeof detail) => (current = next) };
  }

  it("shows the items, the amounts, the address, the payment and the timeline", async () => {
    show(
      orderDetail({
        status: "SHIPPING",
        tracking_no: "GHN123",
        can_cancel: false,
        history: [
          { status: "SHIPPING", created_at: "2026-12-04T02:00:00Z", note: null },
          { status: "AWAITING_CONFIRMATION", created_at: "2026-12-03T07:20:00Z", note: null },
          { status: "CONFIRMED", created_at: "2026-12-03T09:00:00Z", note: "Mirra đóng gói" },
        ],
      }),
    );

    expect(await screen.findByRole("heading", { name: "Đơn #2612030007" })).toBeInTheDocument();
    const item = within(screen.getByRole("article", { name: "Linh Lan Dress" }));
    expect(item.getByText("Kem · M · x1")).toBeInTheDocument();
    expect(item.getByRole("link", { name: "Linh Lan Dress" })).toHaveAttribute(
      "href",
      "/products/linh-lan-dress",
    );
    expect(screen.getByText(t.detail.free)).toBeInTheDocument();
    expect(screen.getByText("Nguyễn Thu Hà · 0912345678")).toBeInTheDocument();
    expect(
      screen.getByText("Số 12, ngõ 90 Linh Đàm, Phường Hoàng Liệt, Thành phố Hà Nội"),
    ).toBeInTheDocument();
    expect(screen.getByText("Mã vận đơn: GHN123")).toBeInTheDocument();
    // Oldest first, in the shop's time zone and the user's language.
    const timeline = screen.getByRole("heading", { name: t.detail.timeline }).closest("section")!;
    const steps = within(timeline).getAllByRole("listitem");
    expect(steps.map((step) => step.textContent)).toEqual([
      `Chờ xác nhận${dateOf("2026-12-03T07:20:00Z")}`,
      `Đã xác nhận${dateOf("2026-12-03T09:00:00Z")}Ghi chú: Mirra đóng gói`,
      `Đang giao${dateOf("2026-12-04T02:00:00Z")}`,
    ]);
    // Confirmed: the buyer cannot cancel any more (UC10 1a).
    expect(screen.queryByRole("button", { name: t.cancel.action })).not.toBeInTheDocument();
    expect(screen.getByText(t.cancel.cannot)).toBeInTheDocument();
  });

  it("offers to pay a VietQR order that waits (WPAY-04)", async () => {
    show(
      orderDetail({
        status: "AWAITING_PAYMENT",
        payment: { method: "VIETQR", status: "UNPAID", amount: 995_000, paid_at: null },
        history: [{ status: "AWAITING_PAYMENT", created_at: "2026-12-03T07:20:00Z", note: null }],
      }),
    );

    await screen.findByRole("heading", { name: "Đơn #2612030007" });
    expect(screen.getAllByText("VietQR · Chưa thanh toán").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Chờ thanh toán").length).toBeGreaterThan(0); // the badge, the timeline
    expect(screen.getByRole("link", { name: t.payNow })).toHaveAttribute(
      "href",
      `/checkout/payment/${CODE}`,
    );
  });

  it("shows when a VietQR payment was received, and offers nothing more to pay", async () => {
    show(
      orderDetail({
        status: "AWAITING_CONFIRMATION",
        payment: { method: "VIETQR", status: "PAID", amount: 995_000, paid_at: "2026-12-03T07:22:00Z" },
      }),
    );

    await screen.findByRole("heading", { name: "Đơn #2612030007" });
    expect(
      screen.getByText(`VietQR · Đã thanh toán · đã nhận ${dateOf("2026-12-03T07:22:00Z")}`),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: t.payNow })).not.toBeInTheDocument();
  });

  it("cancels with a chosen reason and reads the order again", async () => {
    const { core, set } = show(orderDetail(), {
      [`POST /orders/${CODE}/cancel`]: () => {
        set(orderDetail({ status: "CANCELLED", can_cancel: false }));
        return json(204);
      },
    });

    fireEvent.click(await screen.findByRole("button", { name: t.cancel.action }));
    const dialog = within(await screen.findByRole("alertdialog", { name: t.cancel.title }));
    fireEvent.click(dialog.getByRole("button", { name: t.cancel.confirm }));
    expect(await dialog.findByText(t.cancel.reasonRequired)).toBeInTheDocument();
    expect(core.count(`POST /orders/${CODE}/cancel`)).toBe(0);

    fireEvent.click(dialog.getByRole("radio", { name: t.cancel.wrongOrder }));
    fireEvent.click(dialog.getByRole("button", { name: t.cancel.confirm }));

    expect(await screen.findByText(t.cancel.done)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === `POST /orders/${CODE}/cancel`)?.body).toEqual({
      reason: "Đặt nhầm",
    });
    expect(core.count(`GET /orders/${CODE}`)).toBe(2);
    expect(screen.getByText("Đã hủy")).toBeInTheDocument();
    expect(screen.queryByText(t.cancel.cannot)).not.toBeInTheDocument();
  });

  it("takes a reason of its own under 'Khác', 255 characters at most", async () => {
    const { core } = show();

    fireEvent.click(await screen.findByRole("button", { name: t.cancel.action }));
    const dialog = within(await screen.findByRole("alertdialog"));
    fireEvent.click(dialog.getByRole("radio", { name: t.cancel.other }));
    fireEvent.click(dialog.getByRole("button", { name: t.cancel.confirm }));
    expect(await dialog.findByText(t.cancel.reasonRequired)).toBeInTheDocument();
    expect(dialog.getByLabelText(t.cancel.otherLabel)).toHaveAttribute("aria-invalid", "true");

    fireEvent.change(dialog.getByLabelText(t.cancel.otherLabel), {
      target: { value: "  Đổi sang size L  " },
    });
    fireEvent.click(dialog.getByRole("button", { name: t.cancel.confirm }));

    await waitFor(() => expect(core.count(`POST /orders/${CODE}/cancel`)).toBe(1));
    expect(core.calls.find((call) => call.route === `POST /orders/${CODE}/cancel`)?.body).toEqual({
      reason: "Đổi sang size L",
    });
  });

  it("shows why core-api refused the cancel and reads the order again", async () => {
    const { core, set } = show(orderDetail(), {
      [`POST /orders/${CODE}/cancel`]: () => {
        set(orderDetail({ status: "CONFIRMED", can_cancel: false }));
        return problem(409, "CANNOT_CANCEL");
      },
    });

    fireEvent.click(await screen.findByRole("button", { name: t.cancel.action }));
    const dialog = within(await screen.findByRole("alertdialog"));
    fireEvent.click(dialog.getByRole("radio", { name: t.cancel.changedMind }));
    fireEvent.click(dialog.getByRole("button", { name: t.cancel.confirm }));

    // The dialog closes: the order, read again, cannot be cancelled any more.
    expect(await screen.findByText(vi_.errors.CANNOT_CANCEL)).toBeInTheDocument();
    await waitFor(() => expect(core.count(`GET /orders/${CODE}`)).toBe(2));
    expect(await screen.findByText(t.cancel.cannot)).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("says nothing about cancelling an order that is over", async () => {
    show(orderDetail({ status: "DELIVERED", can_cancel: false }));

    await screen.findByRole("heading", { name: "Đơn #2612030007" });
    expect(screen.queryByRole("button", { name: t.cancel.action })).not.toBeInTheDocument();
    expect(screen.queryByText(t.cancel.cannot)).not.toBeInTheDocument();
  });

  it("treats another customer's order as none", async () => {
    show(orderDetail(), { [`GET /orders/${CODE}`]: () => problem(404, "NOT_FOUND") });

    expect(await screen.findByText(t.notFound)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.backToList })).toHaveAttribute(
      "href",
      "/account/orders",
    );
  });
});

describe("the guest's tracking page (S10)", () => {
  beforeEach(() => navigation.replace.mockReset());

  it("keeps the token of the link in the tab, strips it from the address and sends it as a header", async () => {
    const core = fakeCore({
      ...GUEST_ROUTES,
      [`GET /orders/${CODE}`]: (call: Call) =>
        headerOf(call, "X-Order-Token") === "link-token"
          ? json(200, orderDetail())
          : problem(401, "UNAUTHENTICATED"),
    });
    renderApp(<GuestTracking code={CODE} tokenFromUrl="link-token" />, core);

    expect(await screen.findByRole("heading", { name: "Đơn #2612030007" })).toBeInTheDocument();
    expect(sessionStorage.getItem(tokenKey(CODE))).toBe("link-token");
    expect(navigation.replace).toHaveBeenCalledWith(`/orders/${CODE}`);
    expect(core.calls.find((call) => call.route === `GET /orders/${CODE}`)?.token).toBeNull();
    // A guest may cancel too, with the token.
    expect(screen.getByRole("button", { name: t.cancel.action })).toBeInTheDocument();
  });

  it("uses the token kept earlier when the address has none", async () => {
    sessionStorage.setItem(tokenKey(CODE), "kept-token");
    const core = fakeCore({
      ...GUEST_ROUTES,
      [`GET /orders/${CODE}`]: () => json(200, orderDetail()),
    });
    renderApp(<GuestTracking code={CODE} tokenFromUrl={null} />, core);

    await screen.findByRole("heading", { name: "Đơn #2612030007" });
    expect(headerOf(core.calls.find((call) => call.route === `GET /orders/${CODE}`)!, "X-Order-Token")).toBe(
      "kept-token",
    );
    expect(navigation.replace).not.toHaveBeenCalled();
  });

  it("offers a new link by e-mail once the token has expired", async () => {
    const core = fakeCore({
      ...GUEST_ROUTES,
      [`GET /orders/${CODE}`]: () => problem(410, "ORDER_TOKEN_EXPIRED"),
      [`POST /orders/${CODE}/tracking-link`]: () => new Response(null, { status: 202 }),
    });
    renderApp(<GuestTracking code={CODE} tokenFromUrl="old-token" />, core);

    expect(await screen.findByText(t.track.expired)).toBeInTheDocument();
    const form = within(screen.getByRole("form", { name: t.track.resendTitle }));
    fireEvent.click(form.getByRole("button", { name: t.track.resend }));
    expect(await form.findByText(vi_.auth.validation.emailRequired)).toBeInTheDocument();

    fireEvent.change(form.getByLabelText(t.track.email), {
      target: { value: "thuha.ng@gmail.com" },
    });
    fireEvent.click(form.getByRole("button", { name: t.track.resend }));

    expect(await screen.findByText(t.track.resent)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === `POST /orders/${CODE}/tracking-link`)?.body).toEqual({
      email: "thuha.ng@gmail.com",
    });
  });

  it("asks for the link when there is no token at all", async () => {
    const core = fakeCore(GUEST_ROUTES);
    renderApp(<GuestTracking code={CODE} tokenFromUrl={null} />, core);

    expect(await screen.findByText(t.track.missing)).toBeInTheDocument();
    expect(core.calls.some((call) => call.route.startsWith("GET /orders"))).toBe(false);
  });

  it("sends a signed-in Customer without a token to the account's order", async () => {
    const core = fakeCore(signedInRoutes());
    renderApp(<GuestTracking code={CODE} tokenFromUrl={null} />, core);

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith(`/account/orders/${CODE}`));
    expect(core.calls.some((call) => call.route.startsWith("GET /orders"))).toBe(false);
  });

  it("keeps the S09 answer and the token apart in the tab", () => {
    rememberPlaced(placedOrder({ order_token: "tok" }));
    expect(sessionStorage.getItem(placedKey(CODE))).toContain('"order_token":null');
    expect(sessionStorage.getItem(tokenKey(CODE))).toBe("tok");
  });
});
