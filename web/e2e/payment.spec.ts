// WPAY-01..04: the VietQR path of the checkout (S07) into the payment screen (S08), the states of
// S08 (paid, cancelled, expired, a link that failed, the cancel) and "Thanh toán ngay" on S17 and
// S18, desktop and 390 px. Every answer is the mock's (e2e/core-mock.ts), in the shapes of plan C6
// and ADR 0026.
//
// NOT YET RUN: written while the core routes were being built and the web server of this machine
// was busy; the main session builds (`pnpm build`) and runs it (`pnpm e2e`). The stream is answered
// as a body that ends after its frames: the browser then opens it again after a second, so a test
// that wants a later state answers it on the next opening.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { buildCatalog } from "../src/test/catalog-data.mjs";
import {
  orderDetail,
  orderPage,
  orderSummary,
  paymentEvent,
  paymentOut,
  placedOrder,
  PROVINCES,
  quoteLine,
  quoteOf,
  sseFrames,
  vietqrStarted,
  WARDS,
} from "../src/test/orders-data.mjs";
import { collectErrors, mockCore, problem, sidewaysOverflow, stream, USER } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const STUB = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}`;
const MEDIA = `${STUB}/media`;
const CATALOG = buildCatalog(MEDIA);
const blouse = CATALOG.find((product) => product.slug === "suong-blouse")!;
const BLOUSE_M = blouse.variants.find((item) => item.color === "Kem" && item.size === "M")!.id;
const CODE = "2612030007";

const t = vi.checkout;
const a = vi.addresses;
const o = vi.orders;
const p = vi.payment;

const PAYMENT = `GET /orders/${CODE}/payment`;
const STREAM = `GET /orders/${CODE}/payment/stream`;

type Line = { variant_id: string; quantity: number };

const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString();

const blouseLine = (quantity = 1) =>
  quoteLine(MEDIA, {
    variant_id: BLOUSE_M,
    product_id: blouse.id,
    product_slug: "suong-blouse",
    product_name: "Suong Blouse",
    unit_price: 445_000,
    original_price: 645_000,
    quantity,
  });

/** A placed VietQR order, as `POST /orders` answers it (ADR 0026): unpaid, with its link. */
const vietqrPlaced = (token: string | null = "guest-token") =>
  placedOrder({
    order: { ...placedOrder().order, status: "AWAITING_PAYMENT", total: 463_000 },
    payment: vietqrStarted(inMinutes(15), { amount: 463_000 }),
    order_token: token,
  });

/** The browser's core-api for the checkout and the payment. */
async function core(page: Page, signedIn = false) {
  const mock = await mockCore(page, signedIn);
  mock.routes["GET /products/suong-blouse"] = () => ({ status: 200, body: blouse });
  mock.routes["GET /provinces"] = () => ({ status: 200, body: { items: PROVINCES } });
  mock.routes["GET /provinces/01/wards"] = () => ({ status: 200, body: { items: WARDS["01"] } });
  mock.routes["POST /checkout/quote"] = (body) => {
    const { lines, ward_code } = body as { lines: Line[]; ward_code?: string };
    return {
      status: 200,
      body: quoteOf(
        lines.map((line) => blouseLine(line.quantity)),
        ward_code ?? null,
      ),
    };
  };
  mock.routes["POST /orders"] = () => ({ status: 201, body: vietqrPlaced() });
  mock.routes[PAYMENT] = () => ({ status: 200, body: paymentOut(inMinutes(15), { amount: 463_000 }) });
  mock.routes[STREAM] = () => stream(sseFrames([paymentEvent({ expires_at: inMinutes(15) })]));
  return mock;
}

const form = (page: Page) => page.getByRole("form", { name: t.title });
const summary = (page: Page) => page.getByRole("region", { name: t.summary });
const placeButton = (page: Page) => summary(page).getByRole("button", { name: t.placeOrder });
const qr = (page: Page) => page.getByRole("img", { name: `Mã QR chuyển khoản đơn ${CODE}` });

async function fillGuestForm(page: Page) {
  await form(page).getByLabel(t.email, { exact: true }).fill(USER.email);
  await form(page).getByLabel(a.receiver, { exact: true }).fill("Nguyễn Thu Hà");
  await form(page).getByLabel(a.phone, { exact: true }).fill("0912345678");
  await form(page).getByLabel(a.province, { exact: true }).selectOption("01");
  await form(page).getByLabel(a.ward, { exact: true }).selectOption("00001");
  await form(page).getByLabel(a.street, { exact: true }).fill("Số 12, ngõ 90 Linh Đàm");
}

/** "Mua ngay" on S04, the form filled, VietQR picked and the order placed: S08 opens. */
async function placeVietqr(page: Page) {
  await page.goto("/products/suong-blouse");
  await page.getByRole("group", { name: vi.product.size }).getByText("M", { exact: true }).click();
  await page.getByRole("button", { name: vi.product.buyNow }).click();
  await expect(page).toHaveURL("/checkout");
  await fillGuestForm(page);
  await expect(summary(page)).toContainText("463.000đ");
  await form(page).getByRole("radio", { name: /VietQR/ }).check();
  await expect(form(page).getByText("Quét QR ngân hàng, thanh toán trong 15 phút.")).toBeVisible();
  await placeButton(page).click();
  await expect(page).toHaveURL(`/checkout/payment/${CODE}`);
}

test("WPAY-01: a guest pays by VietQR: S07 → S08 with the QR, the stream says PAID → S09", async ({
  page,
}) => {
  const mock = await core(page);
  // Every opening of the stream says "still waiting" until the test lets the money arrive: the
  // page must not leave S08 while its state is being checked (the first version flipped on the
  // second opening, one second after the first, and lost the race under load).
  let paid = false;
  mock.routes[STREAM] = () =>
    stream(
      sseFrames([
        paid
          ? paymentEvent({
              status: "PAID",
              order_status: "AWAITING_CONFIRMATION",
              paid_at: new Date().toISOString(),
              expires_at: inMinutes(15),
            })
          : paymentEvent({ expires_at: inMinutes(15) }),
      ]),
    );
  mock.routes[`GET /orders/${CODE}`] = () => ({
    status: 200,
    body: orderDetail(MEDIA, {
      status: "AWAITING_CONFIRMATION",
      total: 463_000,
      payment: { method: "VIETQR", status: "PAID", amount: 463_000, paid_at: new Date().toISOString() },
    }),
  });
  const errors = collectErrors(page);

  await placeVietqr(page);

  const order = mock.calls.find((call) => call.route === "POST /orders")!;
  expect(order.body).toMatchObject({ payment_method: "VIETQR", expected_total: 463_000 });
  // S08: the QR, the amount, the content, the account, the countdown; asked with the token.
  await expect(qr(page)).toBeVisible();
  await expect(page.getByText("463.000đ", { exact: true })).toBeVisible();
  await expect(page.getByText(CODE, { exact: true })).toBeVisible();
  await expect(page.getByText(`FAKE000${CODE}`)).toBeVisible();
  await expect(page.getByText(/^1[45]:[0-5]\d$/)).toBeVisible();
  await expect(page.getByRole("link", { name: p.openPayos })).toHaveAttribute(
    "href",
    `http://localhost:3000/dev/payos/${CODE}`,
  );
  await expect(page.getByRole("button", { name: o.cancel.action })).toBeVisible();
  const read = mock.calls.find((call) => call.route === PAYMENT)!;
  expect(read.orderToken).toBe("guest-token");
  expect(read.token).toBeNull();
  await expect.poll(() => mock.count(STREAM)).toBeGreaterThan(0);
  expect(mock.calls.find((call) => call.route === STREAM)?.orderToken).toBe("guest-token");
  expect(mock.calls.find((call) => call.route === STREAM)?.query).toBe("");
  // The main actions are touch targets: 44 px at least (B8), the copy button too.
  const box = await page.getByRole("button", { name: o.cancel.action }).boundingBox();
  expect(box!.height).toBeGreaterThanOrEqual(44);
  const copyBox = await page.getByRole("button", { name: p.copyOf }).boundingBox();
  expect(copyBox!.height).toBeGreaterThanOrEqual(44);
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);

  // The money arrives: the next opening of the stream (a second after the last one ended) says
  // PAID, S08 goes to S09, which reads the order again and says so.
  paid = true;
  await expect(page).toHaveURL(`/checkout/success/${CODE}`, { timeout: 15_000 });
  await expect(page.getByRole("heading", { name: o.placed.title })).toBeVisible();
  await expect(page.getByText("Đã thanh toán 463.000đ qua VietQR.")).toBeVisible();
  expect(mock.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("WPAY-02: the stream says CANCELLED; past the deadline the screen waits for the shop's clock", async ({
  page,
}) => {
  const mock = await core(page);
  mock.routes[STREAM] = () => stream(sseFrames([paymentEvent({ order_status: "CANCELLED" })]));
  const errors = collectErrors(page);

  await placeVietqr(page);

  await expect(page.getByText(p.cancelled)).toBeVisible();
  await expect(page.getByRole("link", { name: p.viewOrder })).toHaveAttribute("href", `/orders/${CODE}`);
  await expect(qr(page)).toHaveCount(0);

  // Expired: the banner, then the payment read again until it says CANCELLED (10 s apart).
  let reads = 0;
  mock.routes[PAYMENT] = () => ({
    status: 200,
    body: paymentOut(inMinutes(-1), ++reads >= 2 ? { order_status: "CANCELLED" } : {}),
  });
  mock.routes[STREAM] = () => stream(sseFrames([paymentEvent({ expires_at: inMinutes(-1) })]));
  await page.goto(`/checkout/payment/${CODE}`);

  await expect(page.getByRole("alert").filter({ hasText: p.expired })).toBeVisible();
  await expect(qr(page)).toHaveCount(0);
  await expect(page.getByText(p.cancelled)).toBeVisible({ timeout: 20_000 });
  expect(reads).toBeGreaterThanOrEqual(2);
  expect(mock.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("WPAY-03: a link that failed offers to try again; the buyer cancels from S08", async ({
  page,
}) => {
  const mock = await core(page);
  let reads = 0;
  let cancelled = false;
  mock.routes[PAYMENT] = () => ({
    status: 200,
    body: paymentOut(inMinutes(15), {
      amount: 463_000,
      ...(++reads === 1 ? { qr_code: null, account: null, link_error: "PAYMENT_GATEWAY_ERROR" } : {}),
      ...(cancelled ? { order_status: "CANCELLED" } : {}),
    }),
  });
  mock.routes[`POST /orders/${CODE}/cancel`] = () => {
    cancelled = true;
    return { status: 204 };
  };
  const errors = collectErrors(page);

  await placeVietqr(page);

  const alert = page.getByRole("alert").filter({ hasText: p.linkFailed });
  await expect(alert).toBeVisible();
  await expect(alert).toContainText(vi.errors.PAYMENT_GATEWAY_ERROR);
  await expect(page.getByRole("link", { name: p.openPayos })).toBeVisible();
  await expect(qr(page)).toHaveCount(0);

  await page.getByRole("button", { name: p.retry }).click();
  await expect(qr(page)).toBeVisible();
  await expect(alert).toHaveCount(0);

  // The copy button says so for a moment. Chromium grants the clipboard only when asked
  // (Playwright's contexts start without it); the fallback command covers browsers that refuse.
  await page.context().grantPermissions(["clipboard-write"]);
  await page.getByRole("button", { name: p.copyOf }).click();
  await expect(page.getByRole("button", { name: p.copyOf })).toContainText(p.copied);
  expect(await page.evaluate(() => navigator.clipboard.readText().catch(() => "unreadable"))).toMatch(
    new RegExp(`^(${CODE}|unreadable)$`),
  );

  await page.getByRole("button", { name: o.cancel.action }).click();
  const dialog = page.getByRole("alertdialog", { name: o.cancel.title });
  await dialog.getByRole("radio", { name: o.cancel.changedMind }).check();
  await dialog.getByRole("button", { name: o.cancel.confirm }).click();

  await expect(page.getByText(p.cancelled)).toBeVisible();
  const cancel = mock.calls.find((call) => call.route === `POST /orders/${CODE}/cancel`)!;
  expect(cancel.body).toEqual({ reason: "Đổi ý" });
  expect(cancel.orderToken).toBe("guest-token");
  await expect(page.getByRole("button", { name: o.cancel.action })).toHaveCount(0);
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(mock.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("WPAY-04: a Customer's unpaid VietQR order offers 'Thanh toán ngay' on S17 and S18, back to S08", async ({
  page,
}) => {
  const mock = await core(page, true);
  mock.routes["GET /orders"] = () => ({
    status: 200,
    body: orderPage([
      orderSummary(MEDIA, {
        status: "AWAITING_PAYMENT",
        payment: { method: "VIETQR", status: "UNPAID" },
      }),
    ]),
  });
  mock.routes[`GET /orders/${CODE}`] = () => ({
    status: 200,
    body: orderDetail(MEDIA, {
      status: "AWAITING_PAYMENT",
      payment: { method: "VIETQR", status: "UNPAID", amount: 995_000, paid_at: null },
      history: [{ status: "AWAITING_PAYMENT", created_at: "2026-12-03T07:20:00Z", note: null }],
    }),
  });
  mock.routes[PAYMENT] = () => ({ status: 200, body: paymentOut(inMinutes(15)) });
  const errors = collectErrors(page);

  await page.goto("/account/orders");
  const card = page.getByRole("list", { name: o.list }).getByRole("article").first();
  await expect(card).toContainText("VietQR · Chưa thanh toán");
  await expect(card.getByRole("link", { name: `Thanh toán đơn ${CODE}` })).toHaveAttribute(
    "href",
    `/checkout/payment/${CODE}`,
  );

  await card.getByRole("link", { name: `Xem chi tiết đơn ${CODE}` }).click();
  await expect(page).toHaveURL(`/account/orders/${CODE}`);
  await expect(page.getByText("Chờ thanh toán").first()).toBeVisible();
  await page.getByRole("link", { name: o.payNow }).click();

  // S08 for a Customer: the session, no token; the way back leads into the account.
  await expect(page).toHaveURL(`/checkout/payment/${CODE}`);
  await expect(qr(page)).toBeVisible();
  const read = mock.calls.find((call) => call.route === PAYMENT)!;
  expect(read.token).toMatch(/^access-/);
  expect(read.orderToken).toBeNull();
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(mock.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("WPAY-04b: another customer's order, or a stranger's, is none on S08", async ({ page }) => {
  const mock = await core(page, true);
  mock.routes[PAYMENT] = () => problem(404, "NOT_FOUND");
  collectErrors(page, [`/orders/${CODE}/payment`]);

  await page.goto(`/checkout/payment/${CODE}`);

  await expect(page.getByText(p.notFound)).toBeVisible();
  expect(mock.count(STREAM)).toBe(0);
});
