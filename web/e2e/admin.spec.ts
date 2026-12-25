// WADM-E1..E5: the back office in the browser (A01, A02, A05 and the refunds; plan C7) with the
// core API mocked by e2e/core-mock.ts in the shapes of plan C7. Desktop only (B8): the mobile
// project skips these.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import {
  ADMIN_USER,
  adminOrderDetail,
  adminOrderSummary,
  ledgerRow,
  ORDER_ID,
  pageOf,
  PAYMENT_ID,
  refundRow,
  staffActions,
  STAFF_USER,
  STOCK_ROWS,
  stockRow,
} from "../src/test/admin-data.mjs";
import { reportSummary } from "../src/test/administration-data.mjs";
import { collectErrors, mockCore, problem, sidewaysOverflow } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const MEDIA = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}/media`;
const t = vi.admin;

/** The detail as the mock mutates it: the data file infers `null` fields too narrowly. */
type Detail = Omit<ReturnType<typeof adminOrderDetail>, "tracking_no" | "payment" | "history"> & {
  tracking_no: string | null;
  payment: Record<string, unknown>;
  history: unknown[];
};
type Body = Record<string, unknown>;

/** A signed-in staff member (or Admin) whose core answers the C7 routes from `state`. */
async function staff(page: Page, user = STAFF_USER) {
  const core = await mockCore(page, true);
  core.user = { ...user };
  const role = user.role;
  const state = {
    detail: adminOrderDetail(MEDIA, {}, role) as unknown as Detail,
    refunds: [refundRow()],
    stock: STOCK_ROWS.map((row) => ({ ...row })),
  };
  const move = (status: string, extra: Partial<Detail> = {}) => {
    state.detail = {
      ...state.detail,
      ...extra,
      status,
      actions: staffActions(status, role),
      history: [...state.detail.history, { status, created_at: new Date().toISOString(), note: null, actor: null }],
    };
    return { status: 200, body: state.detail };
  };
  core.routes["GET /admin/orders"] = () => ({
    status: 200,
    body: pageOf([adminOrderSummary(MEDIA, { status: state.detail.status })]),
  });
  core.routes[`GET /admin/orders/${ORDER_ID}`] = () => ({ status: 200, body: state.detail });
  core.routes[`POST /admin/orders/${ORDER_ID}/confirm`] = () => move("CONFIRMED");
  core.routes[`POST /admin/orders/${ORDER_ID}/ship`] = (body) =>
    move("SHIPPING", { tracking_no: ((body as Body).tracking_no as string) ?? null });
  core.routes[`POST /admin/orders/${ORDER_ID}/deliver`] = () =>
    move("DELIVERED", { payment: { ...state.detail.payment, status: "PAID", paid_at: new Date().toISOString() } });
  core.routes[`POST /admin/orders/${ORDER_ID}/cancel`] = (body) =>
    (body as Body).reason ? move("CANCELLED") : problem(422, "VALIDATION_ERROR", { errors: [{ field: "reason", message: "required" }] });
  core.routes["GET /admin/refunds"] = (_body, url) => ({
    status: 200,
    body: pageOf(state.refunds.filter((row) => row.status === (url?.searchParams.get("status") ?? "REFUND_REQUIRED"))),
  });
  core.routes[`POST /admin/payments/${PAYMENT_ID}/refund`] = (body) => {
    const row = state.refunds.find((item) => item.payment_id === PAYMENT_ID)!;
    Object.assign(row, { status: "REFUNDED", refund_txn_ref: (body as Body).refund_txn_ref, refunded_at: new Date().toISOString() });
    return { status: 200, body: row };
  };
  core.routes["GET /admin/inventory"] = (_body, url) => ({
    status: 200,
    body: pageOf(url?.searchParams.get("low_stock") === "true" ? state.stock.filter((row) => row.low_stock) : state.stock),
  });
  core.routes["POST /admin/inventory/adjustments"] = (body) => {
    const { variant_id, delta } = body as { variant_id: string; delta: number };
    const row = state.stock.find((item) => item.variant_id === variant_id)!;
    if (row.stock + delta < 0) return problem(409, "INVALID_QUANTITY", { extensions: { stock: row.stock } });
    row.stock += delta;
    row.low_stock = row.stock <= 3;
    return { status: 201, body: row };
  };
  core.routes["GET /admin/inventory/ledger"] = () => ({ status: 200, body: pageOf([ledgerRow()]) });
  return { core, state };
}

const bodyOf = (core: Awaited<ReturnType<typeof mockCore>>, route: string) =>
  core.calls.find((call) => call.route === route)?.body;
const dialog = (page: Page) => page.getByRole("dialog");

test.beforeEach(({ isMobile }) => {
  test.skip(isMobile, "The back office is desktop only (B8)");
});

test("ADR 0052: an Admin signs in to the dashboard, its charts drawn, and changes the period", async ({ page }) => {
  const { core } = await staff(page, ADMIN_USER);
  core.signedIn = false;
  const errors = collectErrors(page);
  core.routes["GET /admin/reports/summary"] = (_body, url) => {
    const from = url!.searchParams.get("from")!;
    const days = Math.round((Date.parse(url!.searchParams.get("to")!) - Date.parse(from)) / 86_400_000) + 1;
    const revenue_by_day = Array.from({ length: days }, (_, n) => ({
      date: new Date(Date.parse(from) + n * 86_400_000).toISOString().slice(0, 10),
      revenue: 40_000_000 + ((n * 7) % 5) * 6_000_000,
      orders: 30 + (n % 4),
    }));
    return { status: 200, body: { ...reportSummary(), from, to: url!.searchParams.get("to"), revenue_by_day } };
  };

  await page.goto("/login");
  await page.getByLabel(vi.auth.fields.email).fill(ADMIN_USER.email);
  await page.getByLabel(vi.auth.fields.password, { exact: true }).fill("matkhau12");
  await page.getByRole("main").getByRole("button", { name: vi.login.submit }).click();
  await expect(page).toHaveURL("/admin");
  await expect(page.getByRole("heading", { level: 1, name: t.dashboard.title })).toBeVisible();
  await expect(page.getByRole("link", { name: new RegExp(`^${t.dashboard.pending}`) })).toContainText("1");

  // Drawn: the line, a slice per status that has orders, a bar per product.
  await expect(page.locator(".recharts-area-curve")).toBeVisible();
  await expect(page.locator(".recharts-pie-sector")).toHaveCount(3);
  await expect(page.locator(".recharts-bar-rectangle")).toHaveCount(2);
  await page.locator(".recharts-surface").first().hover();
  await expect(page.locator(".recharts-tooltip-wrapper").first()).toContainText("đơn");
  expect(await sidewaysOverflow(page)).toBe(0);
  await page.setViewportSize({ width: 1024, height: 800 });
  expect(await sidewaysOverflow(page)).toBe(0);

  await page.getByRole("link", { name: t.dashboard.periods.today }).click();
  await expect(page).toHaveURL("/admin?period=today");
  await expect(page.getByRole("heading", { name: t.dashboard.revenueWeek })).toBeVisible();
  expect(errors).toEqual([]);
});

test("WADM-E1: Staff confirm, ship and deliver an order from the list", async ({ page }) => {
  const { core } = await staff(page);
  const errors = collectErrors(page);

  await page.goto("/admin/orders");
  await expect(page.getByRole("heading", { name: t.ordersList.title })).toBeVisible();
  const nav = page.getByRole("navigation", { name: t.nav });
  await expect(nav.getByRole("link")).toHaveText([
    t.dashboardNav, // ADR 0052
    t.orders,
    t.assistantNav, // ADR 0042
    t.supportNav, // ADR 0046
    t.customersNav,
    t.productsNav,
    t.inventory,
    t.ledger,
    t.faqsNav,
  ]);
  expect(await sidewaysOverflow(page)).toBe(0);

  const table = page.getByRole("table", { name: t.ordersList.table });
  await expect(table.getByText("2612030007")).toBeVisible();
  await expect(table.getByText("Chờ xác nhận")).toBeVisible();
  expect(core.calls.find((call) => call.route === "GET /admin/orders")?.query).toBe("?page=1&page_size=20");
  await table.getByRole("link", { name: "Mở đơn 2612030007" }).click();
  await expect(page).toHaveURL(`/admin/orders/${ORDER_ID}`);
  await expect(page.getByRole("heading", { name: "Đơn #2612030007" })).toBeVisible();

  // A Customer's order: confirmed with one press.
  await page.getByRole("button", { name: t.actions.confirm }).click();
  await expect(page.getByText(t.order.updated)).toBeVisible();
  expect(bodyOf(core, `POST /admin/orders/${ORDER_ID}/confirm`)).toEqual({});

  await page.getByRole("button", { name: t.actions.ship }).click();
  await dialog(page).getByLabel(t.shipDialog.tracking).fill("GHN123");
  await dialog(page).getByRole("button", { name: t.shipDialog.submit }).click();
  await expect(dialog(page)).toBeHidden();
  await expect(page.getByText("Mã vận đơn: GHN123")).toBeVisible();
  expect(bodyOf(core, `POST /admin/orders/${ORDER_ID}/ship`)).toEqual({ tracking_no: "GHN123" });

  // Staff may not cancel a shipping order (B6 3-3-1): core did not offer it, so there is no button.
  await expect(page.getByRole("button", { name: t.actions.cancel })).toHaveCount(0);
  await page.getByRole("button", { name: t.actions.deliver }).click();
  expect(core.count(`POST /admin/orders/${ORDER_ID}/deliver`)).toBe(0);
  await dialog(page).getByRole("button", { name: t.deliverDialog.submit }).click();
  await expect(page.getByText(t.order.noActions)).toBeVisible();
  await expect(page.getByText("COD · Đã thanh toán").first()).toBeVisible();
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("WADM-E2: Staff cancel a waiting order with a reason", async ({ page }) => {
  const { core } = await staff(page);

  await page.goto(`/admin/orders/${ORDER_ID}`);
  await page.getByRole("button", { name: t.actions.cancel }).click();
  await dialog(page).getByRole("button", { name: t.cancelDialog.submit }).click();
  await expect(dialog(page).getByText(t.validation.reasonRequired)).toBeVisible();
  expect(core.count(`POST /admin/orders/${ORDER_ID}/cancel`)).toBe(0);

  await dialog(page).getByRole("radio", { name: t.cancelDialog.customerAsked }).click();
  await dialog(page).getByRole("button", { name: t.cancelDialog.submit }).click();
  await expect(dialog(page)).toBeHidden();
  await expect(page.getByText(t.order.updated)).toBeVisible();
  await expect(page.getByText(t.order.noActions)).toBeVisible();
  expect(bodyOf(core, `POST /admin/orders/${ORDER_ID}/cancel`)).toEqual({ reason: t.cancelDialog.customerAsked });
});

test("WADM-E3: an Admin settles a refund", async ({ page }) => {
  const { core } = await staff(page, ADMIN_USER);

  await page.goto("/admin/refunds");
  const nav = page.getByRole("navigation", { name: t.nav });
  await expect(nav.getByRole("link", { name: t.refunds })).toHaveAttribute("aria-current", "page");
  const table = page.getByRole("table", { name: t.refundsList.table });
  await expect(table.getByText("995.000đ")).toBeVisible();

  await table.getByRole("button", { name: "Đã hoàn tiền đơn 2612030007" }).click();
  await dialog(page).getByRole("button", { name: t.refundsList.submit }).click();
  await expect(dialog(page).getByText(t.validation.txnRefRequired)).toBeVisible();
  await dialog(page).getByLabel(t.refundsList.ref).fill("FT-REF-1");
  await dialog(page).getByRole("button", { name: t.refundsList.submit }).click();

  await expect(page.getByText("Đơn #2612030007: thanh toán chuyển sang Đã hoàn tiền.")).toBeVisible();
  await expect(page.getByText(t.refundsList.empty)).toBeVisible();
  expect(bodyOf(core, `POST /admin/payments/${PAYMENT_ID}/refund`)).toEqual({ refund_txn_ref: "FT-REF-1" });

  await page.getByRole("link", { name: "Đã hoàn tiền" }).click();
  await expect(page).toHaveURL("/admin/refunds?status=REFUNDED");
  await expect(page.getByRole("table", { name: t.refundsList.table }).getByText("FT-REF-1")).toBeVisible();
});

test("WADM-E4: Staff receive stock for a low SKU, never below zero", async ({ page }) => {
  const { core } = await staff(page);

  await page.goto("/admin/inventory?low_stock=true");
  const table = page.getByRole("table", { name: t.inventoryList.table });
  await expect(table.getByRole("row")).toHaveCount(2); // the header and the one low row
  await expect(table.getByText(t.inventoryList.low)).toBeVisible();
  await expect(page.getByRole("checkbox", { name: t.inventoryList.lowOnly })).toBeChecked();

  await table.getByRole("button", { name: "Điều chỉnh tồn MR-D2611-KEM-S" }).click();
  await dialog(page).getByLabel(t.inventoryList.reason).selectOption("ADJUST");
  await dialog(page).getByLabel(t.inventoryList.delta).fill("-5");
  await dialog(page).getByRole("button", { name: t.inventoryList.submit }).click();
  await expect(dialog(page).getByText(t.validation.stockNegative)).toBeVisible();
  expect(core.count("POST /admin/inventory/adjustments")).toBe(0);

  await dialog(page).getByLabel(t.inventoryList.reason).selectOption("RECEIVE");
  await dialog(page).getByLabel(t.inventoryList.delta).fill("10");
  await expect(dialog(page).getByText("Tồn sau điều chỉnh: 12")).toBeVisible();
  await dialog(page).getByRole("button", { name: t.inventoryList.submit }).click();

  await expect(page.getByText("Đã ghi điều chỉnh cho MR-D2611-KEM-S.")).toBeVisible();
  expect(bodyOf(core, "POST /admin/inventory/adjustments")).toEqual({
    variant_id: stockRow().variant_id,
    delta: 10,
    reason: "RECEIVE",
    note: null,
  });
  // No longer low: the filtered list is empty once read again.
  await expect(page.getByText(t.inventoryList.empty)).toBeVisible();

  await page.getByRole("checkbox", { name: t.inventoryList.lowOnly }).uncheck();
  await expect(page).toHaveURL("/admin/inventory");
  await expect(table.getByText("12")).toBeVisible();
  await table.getByRole("link", { name: "Sổ kho của MR-D2611-KEM-S" }).click();
  await expect(page).toHaveURL(/\/admin\/inventory\/ledger\?variant_id=/);
  await expect(page.getByRole("table", { name: t.ledgerList.table }).getByText("-1")).toBeVisible();
});

test("WADM-E6: the ledger from the menu shows every variant", async ({ page }) => {
  const { core } = await staff(page);
  await page.setViewportSize({ width: 1024, height: 768 }); // the narrowest supported (D12)

  await page.goto("/admin/orders?payment_status=UNPAID");
  await expect(page.getByRole("table", { name: t.ordersList.table })).toBeVisible();
  expect(await sidewaysOverflow(page)).toBe(0);
  await page.getByRole("navigation", { name: t.nav }).getByRole("link", { name: t.ledger }).click();

  await expect(page).toHaveURL("/admin/inventory/ledger");
  await expect(page.getByRole("table", { name: t.ledgerList.table }).getByText("-1")).toBeVisible();
  expect(core.calls.find((call) => call.route === "GET /admin/inventory/ledger")?.query).toBe("?page=1&page_size=20");
});

test("WADM-E5: a Customer is sent to the shop, a guest to the sign-in screen", async ({ page }) => {
  const core = await mockCore(page, true); // the default user is a Customer
  await page.goto("/admin/orders");
  await expect(page).toHaveURL("/");
  await expect(page.getByText(vi.shop.notice.staffOnly)).toBeVisible();
  expect(core.calls.some((call) => call.route.startsWith("GET /admin"))).toBe(false);

  core.signedIn = false;
  await page.goto("/admin/inventory");
  await expect(page).toHaveURL("/login?next=%2Fadmin%2Finventory");
});
