// WADM-01..04: the admin frame's guard (ADR 0015), the orders list A01 with its filters and pages,
// and the order detail A02 with its transitions per status and role (plan C7), against a fake
// core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CUSTOMER, fakeCore, GUEST_ROUTES, json, problem, signedInRoutes, type Call } from "@/test/core";
import { ADMIN, adminOrderDetail, adminOrderSummary, ORDER_ID, pageOf, STAFF } from "@/test/admin";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { ShopNotice } from "@/components/shop/shop-notice";

import { AdminFrame } from "./admin-frame";
import { OrderDetailScreen } from "./order-detail";
import { adminOrdersHref, OrdersTable } from "./orders-table";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), pathname: "/admin/orders" }));
vi.mock("next/navigation", () => ({
  usePathname: () => navigation.pathname,
  useRouter: () => navigation,
}));

const t = vi_.admin;
const LIST = "GET /admin/orders?page=1&page_size=20";
const DETAIL = `GET /admin/orders/${ORDER_ID}`;
const action = (name: string) => `POST /admin/orders/${ORDER_ID}/${name}`;
const dateOf = (iso: string) =>
  new Intl.DateTimeFormat("vi", { dateStyle: "short", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(
    new Date(iso),
  );

afterEach(() => {
  navigation.push.mockReset();
  navigation.replace.mockReset();
  navigation.pathname = "/admin/orders";
});

describe("the admin frame (WADM-01)", () => {
  it("sends a guest to the sign-in screen and back here afterwards", async () => {
    renderApp(<AdminFrame>inner</AdminFrame>, fakeCore(GUEST_ROUTES));

    expect(screen.getByRole("status")).toHaveTextContent(t.loading);
    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/login?next=%2Fadmin%2Forders"));
    expect(screen.queryByText("inner")).not.toBeInTheDocument();
  });

  it("sends a Customer to the shop and shows nothing", async () => {
    renderApp(<AdminFrame>inner</AdminFrame>, fakeCore(signedInRoutes(CUSTOMER)));

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/"));
    expect(screen.queryByText("inner")).not.toBeInTheDocument();

    // The home page says why, the next page no longer does.
    navigation.pathname = "/";
    const shop = renderApp(<ShopNotice />, fakeCore(GUEST_ROUTES));
    expect(await screen.findByText(vi_.shop.notice.staffOnly)).toBeInTheDocument();
    shop.unmount();
    navigation.pathname = "/products";
    renderApp(<ShopNotice />, fakeCore(GUEST_ROUTES)).unmount();
    navigation.pathname = "/";
    renderApp(<ShopNotice />, fakeCore(GUEST_ROUTES));
    expect(screen.queryByText(vi_.shop.notice.staffOnly)).not.toBeInTheDocument();
  });

  it("lets Staff in, without the refunds", async () => {
    renderApp(<AdminFrame>inner</AdminFrame>, fakeCore(signedInRoutes(STAFF)));

    expect(await screen.findByText("inner")).toBeInTheDocument();
    const nav = within(screen.getByRole("navigation", { name: t.nav }));
    expect(nav.getAllByRole("link").map((link) => link.textContent)).toEqual([
      t.dashboardNav, // ADR 0052
      t.orders,
      t.assistantNav, // ADR 0042
      t.supportNav, // ADR 0046: Staff read a conversation by its support code
      t.customersNav, // A08, Staff read customers (C9 D1)
      t.productsNav,
      t.inventory,
      t.ledger,
      t.faqsNav,
    ]);
    expect(nav.getByRole("link", { name: t.orders })).toHaveAttribute("aria-current", "page");
    expect(nav.getByRole("link", { name: t.supportNav })).toHaveAttribute("href", "/admin/support");
    expect(screen.getByText(STAFF.full_name)).toBeInTheDocument();
    expect(screen.getByText(t.role.STAFF)).toBeInTheDocument();
    expect(navigation.replace).not.toHaveBeenCalled();
  });

  it("lets an Admin in, with the refunds", async () => {
    navigation.pathname = "/admin/inventory/ledger";
    renderApp(<AdminFrame>inner</AdminFrame>, fakeCore(signedInRoutes(ADMIN)));

    await screen.findByText("inner");
    const nav = within(screen.getByRole("navigation", { name: t.nav }));
    expect(nav.getAllByRole("link").map((link) => link.textContent)).toEqual([
      t.dashboardNav, // ADR 0052
      t.orders,
      t.assistantNav, // ADR 0042
      t.supportNav, // ADR 0046
      t.customersNav,
      t.productsNav,
      t.refunds,
      t.inventory,
      t.ledger,
      t.faqsNav,
      t.reportsNav, // A10, A09, A11: Admin only (C9)
      t.staffNav,
      t.settingsNav,
      t.tracesNav, // A12, Admin only (C10)
    ]);
    expect(nav.getByRole("link", { name: t.ledger })).toHaveAttribute("aria-current", "page");
    expect(nav.getByRole("link", { name: t.supportNav })).toHaveAttribute("href", "/admin/support");
    expect(nav.getByRole("link", { name: t.inventory })).not.toHaveAttribute("aria-current");
  });

  it("marks the dashboard on its own address only", async () => {
    navigation.pathname = "/admin";
    const home = renderApp(<AdminFrame>inner</AdminFrame>, fakeCore(signedInRoutes(ADMIN)));
    await screen.findByText("inner");
    expect(screen.getByRole("link", { name: t.dashboardNav })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: t.dashboardNav })).toHaveAttribute("href", "/admin");
    home.unmount();

    navigation.pathname = `/admin/orders/${ORDER_ID}`;
    renderApp(<AdminFrame>inner</AdminFrame>, fakeCore(signedInRoutes(ADMIN)));
    await screen.findByText("inner");
    expect(screen.getByRole("link", { name: t.orders })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: t.dashboardNav })).not.toHaveAttribute("aria-current");
  });

  it("marks the products entry on the product editor", async () => {
    navigation.pathname = "/admin/products/new";
    renderApp(<AdminFrame>inner</AdminFrame>, fakeCore(signedInRoutes(STAFF)));

    await screen.findByText("inner");
    const nav = within(screen.getByRole("navigation", { name: t.nav }));
    expect(nav.getByRole("link", { name: t.productsNav })).toHaveAttribute("aria-current", "page");
    expect(nav.getByRole("link", { name: t.faqsNav })).toHaveAttribute("href", "/admin/faqs");
  });

  it("goes back to the shop once signed out from here", async () => {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      "POST /auth/logout": () => json(204),
    });
    renderApp(<AdminFrame>inner</AdminFrame>, core);

    fireEvent.click(await screen.findByRole("button", { name: t.signOut }));

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/"));
  });
});

describe("the orders list (WADM-02)", () => {
  it("lists the orders with their customer, total, payment and state, and links to each", async () => {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      [LIST]: () =>
        json(
          200,
          pageOf(
            [
              adminOrderSummary({ status: "SHIPPING", total: 1_640_000, tracking_no: "GHN123" }),
              adminOrderSummary({
                id: "o-2",
                code: "2612020001",
                is_guest: true,
                email: "guest@example.com",
                payment: { method: "VIETQR", status: "PAID" },
              }),
            ],
            1,
            20,
            41,
          ),
        ),
    });
    renderApp(<OrdersTable filter={{ page: 1 }} />, core);

    const table = within(await screen.findByRole("table", { name: t.ordersList.table }));
    const [first, second] = table.getAllByRole("row").slice(1);
    expect(within(first).getByText("2612030007")).toBeInTheDocument();
    expect(within(first).getByText(dateOf("2026-12-03T07:20:00Z"))).toBeInTheDocument();
    expect(within(first).getByText("Nguyễn Thu Hà")).toBeInTheDocument();
    expect(within(first).getByText("1.640.000đ")).toBeInTheDocument();
    expect(within(first).getByText("COD · Chưa thanh toán")).toBeInTheDocument();
    expect(within(first).getByText("Đang giao")).toBeInTheDocument();
    expect(within(first).getByRole("link", { name: "Mở đơn 2612030007" })).toHaveAttribute(
      "href",
      `/admin/orders/${ORDER_ID}`,
    );
    expect(within(second).getByText(/guest@example.com · Khách vãng lai/)).toBeInTheDocument();
    expect(within(second).getByText("VietQR · Đã thanh toán")).toBeInTheDocument();

    const pages = within(screen.getByRole("navigation", { name: t.pagination }));
    expect(pages.getByText("Hiển thị 1–20 trong 41")).toBeInTheDocument();
    expect(pages.getByText("Trang 1/3")).toBeInTheDocument();
    expect(pages.getByRole("link", { name: t.next })).toHaveAttribute("href", "/admin/orders?page=2");
    expect(pages.queryByRole("link", { name: t.previous })).not.toBeInTheDocument();

    const tabs = within(screen.getByRole("navigation", { name: t.ordersList.tabs }));
    expect(tabs.getAllByRole("link")).toHaveLength(9);
    expect(tabs.getByRole("link", { name: t.ordersList.all })).toHaveAttribute("aria-current", "page");
    expect(tabs.getByRole("link", { name: "Đã giao" })).toHaveAttribute("href", "/admin/orders?status=DELIVERED");
  });

  it("asks by status, search and page, and says when nothing matches", async () => {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      "GET /admin/orders?status=DELIVERED&q=0912&page=2&page_size=20": () => json(200, pageOf([], 2, 20, 0)),
    });
    renderApp(<OrdersTable filter={{ status: "DELIVERED", q: "0912", page: 2 }} />, core);

    expect(await screen.findByText(t.ordersList.emptyFiltered)).toBeInTheDocument();
    expect(screen.getByText("Kết quả cho “0912”")).toBeInTheDocument();
    const tabs = within(screen.getByRole("navigation", { name: t.ordersList.tabs }));
    expect(tabs.getByRole("link", { name: "Đã giao" })).toHaveAttribute("aria-current", "page");
    // The search is kept when the tab changes.
    expect(tabs.getByRole("link", { name: "Đang giao" })).toHaveAttribute("href", "/admin/orders?status=SHIPPING&q=0912");
    expect(screen.getByRole("link", { name: t.ordersList.clear })).toHaveAttribute("href", "/admin/orders?status=DELIVERED");
    expect(adminOrdersHref({ status: "SHIPPING", q: "a b", page: 3 })).toBe("/admin/orders?status=SHIPPING&q=a+b&page=3");
  });

  it("searches from the box, back on page one", async () => {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      "GET /admin/orders?status=SHIPPING&page=3&page_size=20": () => json(200, pageOf([], 3, 20, 50)),
    });
    renderApp(<OrdersTable filter={{ status: "SHIPPING", page: 3 }} />, core);

    const box = await screen.findByRole("searchbox", { name: t.ordersList.search });
    fireEvent.change(box, { target: { value: " thuha.ng@gmail.com " } });
    fireEvent.submit(box.closest("form")!);

    expect(navigation.push).toHaveBeenCalledWith("/admin/orders?status=SHIPPING&q=thuha.ng%40gmail.com");
  });

  it("filters by payment and day, keeping the tab and the search", async () => {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      "GET /admin/orders?status=DELIVERED&payment_status=PAID&from=2026-12-01&q=0912&page=1&page_size=20": () =>
        json(200, pageOf([adminOrderSummary()])),
    });
    renderApp(
      <OrdersTable filter={{ status: "DELIVERED", paymentStatus: "PAID", from: "2026-12-01", q: "0912", page: 1 }} />,
      core,
    );

    await screen.findByRole("table", { name: t.ordersList.table });
    const form = within(screen.getByRole("form", { name: t.ordersList.filters }));
    expect(form.getByRole("combobox", { name: t.ordersList.paymentStatus })).toHaveValue("PAID");
    expect(form.getByLabelText(t.ordersList.to)).toHaveAttribute("min", "2026-12-01");
    fireEvent.change(form.getByRole("combobox", { name: t.ordersList.paymentMethod }), { target: { value: "VIETQR" } });
    fireEvent.change(form.getByLabelText(t.ordersList.to), { target: { value: "2026-12-05" } });
    fireEvent.click(form.getByRole("button", { name: t.ordersList.filter }));

    expect(navigation.push).toHaveBeenCalledWith(
      "/admin/orders?status=DELIVERED&payment_status=PAID&payment_method=VIETQR&from=2026-12-01&to=2026-12-05&q=0912",
    );
    expect(form.getByRole("link", { name: t.ordersList.clearFilters })).toHaveAttribute(
      "href",
      "/admin/orders?status=DELIVERED&q=0912",
    );
    const tabs = within(screen.getByRole("navigation", { name: t.ordersList.tabs }));
    expect(tabs.getByRole("link", { name: t.ordersList.all })).toHaveAttribute(
      "href",
      "/admin/orders?payment_status=PAID&from=2026-12-01&q=0912",
    );
  });

  it("asks nothing for a Customer and shows the refusal with a retry", async () => {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      [LIST]: () => problem(403, "FORBIDDEN"),
    });
    renderApp(<OrdersTable filter={{ page: 1 }} />, core);

    expect(await screen.findByRole("alert")).toHaveTextContent(vi_.errors.FORBIDDEN);
    expect(screen.getByRole("button", { name: t.retry })).toBeInTheDocument();
  });
});

describe("the order detail and its actions (WADM-03, WADM-04)", () => {
  type Detail = ReturnType<typeof adminOrderDetail>;
  /** Shows `detail`; `routes` script the actions. The detail read again answers `current`. */
  function show(detail: Detail, user = STAFF, routes: Parameters<typeof fakeCore>[0] = {}) {
    let current = detail;
    const core = fakeCore({
      ...signedInRoutes(user),
      [DETAIL]: () => json(200, current),
      ...routes,
    });
    renderApp(<OrderDetailScreen id={ORDER_ID} />, core);
    return { core, set: (next: Detail) => (current = next) };
  }
  const body = (core: ReturnType<typeof fakeCore>, route: string) =>
    core.calls.find((call: Call) => call.route === route)?.body;
  const dialog = () => within(screen.getByRole("dialog"));

  it("shows the customer, the payment with its references, the timeline with its actors", async () => {
    show(
      adminOrderDetail({
        status: "SHIPPING",
        tracking_no: "GHN123",
        is_guest: true,
        phone_call_checked: true,
        payment: { method: "VIETQR", status: "PAID", paid_at: "2026-12-03T07:22:00Z", gateway_ref: "PAYOS-7", txn_id: "FT2612" },
        history: [
          { status: "AWAITING_PAYMENT", created_at: "2026-12-03T07:20:00Z", note: null, actor: null },
          { status: "AWAITING_CONFIRMATION", created_at: "2026-12-03T07:22:00Z", note: null, actor: null },
          {
            status: "CONFIRMED",
            created_at: "2026-12-03T09:00:00Z",
            note: null,
            actor: { id: STAFF.id, full_name: STAFF.full_name, role: "STAFF" },
          },
          {
            status: "SHIPPING",
            created_at: "2026-12-04T02:00:00Z",
            note: "GHN lấy hàng",
            actor: { id: STAFF.id, full_name: STAFF.full_name, role: "STAFF" },
          },
        ],
      }),
    );

    expect(await screen.findByRole("heading", { name: "Đơn #2612030007" })).toBeInTheDocument();
    expect(screen.getByText("Mã vận đơn: GHN123")).toBeInTheDocument();
    const customer = within(screen.getByRole("heading", { name: t.order.customer }).closest("section")!);
    expect(customer.getByText("Nguyễn Thu Hà · 0912345678")).toBeInTheDocument();
    expect(customer.getByText(t.guest)).toBeInTheDocument();
    expect(customer.getByText(t.order.phoneChecked)).toBeInTheDocument();
    expect(screen.getByText("Số 12, ngõ 90 Linh Đàm, Phường Hoàng Liệt, Thành phố Hà Nội")).toBeInTheDocument();
    const payment = within(screen.getByRole("heading", { name: t.order.payment }).closest("section")!);
    expect(payment.getByText("VietQR · Đã thanh toán")).toBeInTheDocument();
    expect(payment.getByText("Số tiền: 995.000đ")).toBeInTheDocument();
    expect(payment.getByText(`Nhận lúc ${dateOf("2026-12-03T07:22:00Z")}`)).toBeInTheDocument();
    expect(payment.getByText("Mã payOS: PAYOS-7")).toBeInTheDocument();
    expect(payment.getByText("Mã giao dịch: FT2612")).toBeInTheDocument();
    const timeline = within(screen.getByRole("heading", { name: t.order.timeline }).closest("section")!);
    const steps = timeline.getAllByRole("listitem").map((step) => step.textContent);
    expect(steps[2]).toBe(`Đã xác nhận${dateOf("2026-12-03T09:00:00Z")} · bởi Trần Thu Trang`);
    expect(steps[3]).toBe(`Đang giao${dateOf("2026-12-04T02:00:00Z")} · bởi Trần Thu TrangGhi chú: GHN lấy hàng`);
    // Staff on a shipping order: deliver and delivery failed, no cancel (Admin only, B6 3-3-1).
    expect(screen.getAllByRole("button").map((button) => button.textContent)).toEqual([
      t.actions.deliver,
      t.actions.deliveryFailed,
    ]);
  });

  it("draws the buttons from what core allows, and says when there is nothing left", async () => {
    show(adminOrderDetail({ status: "DELIVERED", actions: [] }));

    expect(await screen.findByText(t.order.noActions)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("confirms a Customer's order at once and shows the answer", async () => {
    const after = adminOrderDetail({ status: "CONFIRMED" });
    const { core } = show(adminOrderDetail(), STAFF, { [action("confirm")]: () => json(200, after) });

    fireEvent.click(await screen.findByRole("button", { name: t.actions.confirm }));

    expect(await screen.findByText(t.order.updated)).toBeInTheDocument();
    expect(body(core, action("confirm"))).toEqual({});
    expect(screen.getByRole("button", { name: t.actions.ship })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: t.actions.confirm })).not.toBeInTheDocument();
    expect(core.count(DETAIL)).toBe(1); // the answer is the new detail
  });

  it("asks for the phone call before confirming a guest's COD order (BR13)", async () => {
    const after = adminOrderDetail({ status: "CONFIRMED", is_guest: true, phone_call_checked: true });
    const { core } = show(adminOrderDetail({ is_guest: true }), STAFF, {
      [action("confirm")]: () => json(200, after),
    });

    fireEvent.click(await screen.findByRole("button", { name: t.actions.confirm }));
    expect(dialog().getByRole("heading", { name: "Xác nhận đơn #2612030007" })).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: t.confirmDialog.submit }));

    const box = dialog().getByRole("checkbox", { name: t.confirmDialog.check });
    expect(box).toHaveAttribute("aria-invalid", "true");
    expect(dialog().getByText(t.validation.phoneCheckRequired)).toBeInTheDocument();
    expect(core.count(action("confirm"))).toBe(0);

    fireEvent.click(box);
    fireEvent.click(dialog().getByRole("button", { name: t.confirmDialog.submit }));

    expect(await screen.findByText(t.order.updated)).toBeInTheDocument();
    expect(body(core, action("confirm"))).toEqual({ phone_call_checked: true });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByText(t.order.phoneChecked)).toBeInTheDocument();
  });

  it("shows core's own PHONE_CHECK_REQUIRED under the checkbox", async () => {
    show(adminOrderDetail({ is_guest: true }), STAFF, {
      [action("confirm")]: () => problem(409, "PHONE_CHECK_REQUIRED"),
    });

    fireEvent.click(await screen.findByRole("button", { name: t.actions.confirm }));
    fireEvent.click(dialog().getByRole("checkbox"));
    fireEvent.click(dialog().getByRole("button", { name: t.confirmDialog.submit }));

    expect(await dialog().findByText(t.validation.phoneCheckRequired)).toBeInTheDocument();
  });

  it("ships with a tracking number, or without one", async () => {
    const after = adminOrderDetail({ status: "SHIPPING", tracking_no: "GHN123" });
    const { core } = show(adminOrderDetail({ status: "CONFIRMED" }), STAFF, {
      [action("ship")]: () => json(200, after),
    });

    fireEvent.click(await screen.findByRole("button", { name: t.actions.ship }));
    const field = dialog().getByRole("textbox", { name: t.shipDialog.tracking });
    fireEvent.change(field, { target: { value: "x".repeat(51) } });
    fireEvent.click(dialog().getByRole("button", { name: t.shipDialog.submit }));
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(dialog().getByText(t.validation.trackingTooLong)).toBeInTheDocument();

    fireEvent.change(field, { target: { value: " GHN123 " } });
    fireEvent.click(dialog().getByRole("button", { name: t.shipDialog.submit }));

    expect(await screen.findByText(t.order.updated)).toBeInTheDocument();
    expect(body(core, action("ship"))).toEqual({ tracking_no: "GHN123" });
    expect(screen.getByText("Mã vận đơn: GHN123")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: t.actions.deliver })).toBeInTheDocument();
  });

  it("sends an empty body when no tracking number is typed", async () => {
    const { core } = show(adminOrderDetail({ status: "CONFIRMED" }), STAFF, {
      [action("ship")]: () => json(200, adminOrderDetail({ status: "SHIPPING" })),
    });

    fireEvent.click(await screen.findByRole("button", { name: t.actions.ship }));
    fireEvent.click(dialog().getByRole("button", { name: t.shipDialog.submit }));

    await waitFor(() => expect(core.count(action("ship"))).toBe(1));
    expect(body(core, action("ship"))).toEqual({});
  });

  it("delivers after one more press; a COD payment is then paid", async () => {
    const after = adminOrderDetail({ status: "DELIVERED", payment: { status: "PAID", paid_at: "2026-12-05T03:00:00Z" } });
    const { core } = show(adminOrderDetail({ status: "SHIPPING" }), STAFF, {
      [action("deliver")]: () => json(200, after),
    });

    const button = await screen.findByRole("button", { name: t.actions.deliver });
    button.focus();
    fireEvent.click(button);
    expect(dialog().getByText(t.deliverDialog.textCod)).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: t.close }));
    expect(core.count(action("deliver"))).toBe(0);
    await waitFor(() => expect(button).toHaveFocus()); // the dialog gives the focus back

    fireEvent.click(button);
    fireEvent.click(dialog().getByRole("button", { name: t.deliverDialog.submit }));

    expect(await screen.findByText(t.order.updated)).toBeInTheDocument();
    expect(body(core, action("deliver"))).toEqual({});
    expect(screen.getAllByText("COD · Đã thanh toán").length).toBeGreaterThan(0);
    expect(screen.getByText(t.order.noActions)).toBeInTheDocument();
  });

  it("wants a reason for a failed delivery, then offers the return", async () => {
    const { core } = show(adminOrderDetail({ status: "SHIPPING" }), STAFF, {
      [action("delivery-failed")]: () => json(200, adminOrderDetail({ status: "DELIVERY_FAILED" })),
      [action("return")]: () => json(200, adminOrderDetail({ status: "RETURNED" })),
    });

    fireEvent.click(await screen.findByRole("button", { name: t.actions.deliveryFailed }));
    fireEvent.click(dialog().getByRole("button", { name: t.failDialog.submit }));
    const reason = dialog().getByRole("textbox", { name: t.failDialog.reason });
    expect(reason).toHaveAttribute("aria-invalid", "true");
    expect(dialog().getByText(t.validation.reasonEmpty)).toBeInTheDocument();

    fireEvent.change(reason, { target: { value: "Khách không nhận máy" } });
    fireEvent.click(dialog().getByRole("button", { name: t.failDialog.submit }));

    expect(await screen.findByRole("button", { name: t.actions.return })).toBeInTheDocument();
    expect(body(core, action("delivery-failed"))).toEqual({ reason: "Khách không nhận máy" });

    fireEvent.click(screen.getByRole("button", { name: t.actions.return }));
    expect(dialog().getByText(t.returnDialog.text)).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: t.returnDialog.submit }));
    await waitFor(() => expect(core.count(action("return"))).toBe(1));
    expect(await screen.findByText(t.order.noActions)).toBeInTheDocument();
  });

  it("lets an Admin cancel a confirmed, paid order with a reason chip and warns about the refund", async () => {
    const after = adminOrderDetail({ status: "CANCELLED", payment: { method: "VIETQR", status: "REFUND_REQUIRED" } }, "ADMIN");
    const { core } = show(
      adminOrderDetail({ status: "CONFIRMED", payment: { method: "VIETQR", status: "PAID", paid_at: "2026-12-03T07:22:00Z" } }, "ADMIN"),
      ADMIN,
      { [action("cancel")]: () => json(200, after) },
    );

    fireEvent.click(await screen.findByRole("button", { name: t.actions.cancel }));
    expect(dialog().getByText(t.order.cancelPaid)).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: t.cancelDialog.submit }));
    expect(dialog().getByText(t.validation.reasonRequired)).toBeInTheDocument();
    expect(dialog().getByRole("group")).toHaveAttribute("aria-invalid", "true");

    fireEvent.click(dialog().getByRole("radio", { name: t.cancelDialog.outOfStock }));
    fireEvent.click(dialog().getByRole("button", { name: t.cancelDialog.submit }));

    expect(await screen.findByText(t.order.updated)).toBeInTheDocument();
    expect(body(core, action("cancel"))).toEqual({ reason: t.cancelDialog.outOfStock });
    // The payment now waits for its refund, and the Admin may settle it from here.
    expect(screen.getByText(t.order.refundCard)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: t.refundsList.mark })).toBeInTheDocument();
  });

  it("sends the free text of the other reason", async () => {
    const { core } = show(adminOrderDetail(), STAFF, {
      [action("cancel")]: () => json(200, adminOrderDetail({ status: "CANCELLED" })),
    });

    fireEvent.click(await screen.findByRole("button", { name: t.actions.cancel }));
    expect(dialog().queryByText(t.order.cancelPaid)).not.toBeInTheDocument();
    fireEvent.click(dialog().getByRole("radio", { name: t.cancelDialog.other }));
    fireEvent.change(dialog().getByRole("textbox", { name: t.cancelDialog.otherLabel }), {
      target: { value: "  Khách đặt trùng  " },
    });
    fireEvent.click(dialog().getByRole("button", { name: t.cancelDialog.submit }));

    await waitFor(() => expect(body(core, action("cancel"))).toEqual({ reason: "Khách đặt trùng" }));
  });

  it("shows a refusal by its code and reads the order again when the state moved on", async () => {
    const { core, set } = show(adminOrderDetail(), STAFF, {
      [action("confirm")]: () => problem(409, "INVALID_TRANSITION"),
    });
    await screen.findByRole("button", { name: t.actions.confirm });
    set(adminOrderDetail({ status: "CANCELLED" }));

    fireEvent.click(screen.getByRole("button", { name: t.actions.confirm }));

    expect(await screen.findByRole("alert")).toHaveTextContent(vi_.errors.INVALID_TRANSITION);
    await waitFor(() => expect(core.count(DETAIL)).toBe(2));
    expect(await screen.findByText(t.order.noActions)).toBeInTheDocument();
  });

  it("shows the field core refused inside the dialog", async () => {
    show(adminOrderDetail({ status: "CONFIRMED" }), STAFF, {
      [action("ship")]: () =>
        problem(422, "VALIDATION_ERROR", { errors: [{ field: "tracking_no", message: "too long" }] }),
    });

    fireEvent.click(await screen.findByRole("button", { name: t.actions.ship }));
    fireEvent.change(dialog().getByRole("textbox"), { target: { value: "GHN" } });
    fireEvent.click(dialog().getByRole("button", { name: t.shipDialog.submit }));

    expect(await dialog().findByText(t.validation.trackingTooLong)).toBeInTheDocument();
    expect(dialog().getByRole("textbox")).toHaveAttribute("aria-invalid", "true");
  });

  it("tells Staff where a refund is settled and shows a refunded payment", async () => {
    show(
      adminOrderDetail({
        status: "CANCELLED",
        actions: [],
        payment: { method: "VIETQR", status: "REFUNDED", paid_at: "2026-12-03T07:22:00Z", refund_txn_ref: "FT-REF-1", refunded_at: "2026-12-05T08:00:00Z" },
      }),
    );
    expect(await screen.findByText("Mã hoàn tiền: FT-REF-1")).toBeInTheDocument();
    expect(screen.getByText(`Hoàn lúc ${dateOf("2026-12-05T08:00:00Z")}`)).toBeInTheDocument();
  });

  it("says when the order is not found", async () => {
    show(adminOrderDetail(), STAFF, { [DETAIL]: () => problem(404, "NOT_FOUND") });

    expect(await screen.findByText(t.order.notFound)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.order.back })).toHaveAttribute("href", "/admin/orders");
  });
});
