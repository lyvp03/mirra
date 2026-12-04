// WORD-01..06: checkout (S07, M-Checkout), the order placed (S09), my orders and the detail with
// its cancel (S17, S18) and the guest's tracking page (S10), desktop and 390 px. Pages rendered on
// the server read e2e/stub-core.mjs (the catalog only: orders are private and read in the browser);
// the browser's own requests are mocked with e2e/core-mock.ts.
//
// The core routes of plan C5 section 2 did not exist when this file was written: every answer
// here is the mock's, in the shapes of the plan and ADR 0025.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { buildCatalog } from "../src/test/catalog-data.mjs";
import {
  orderDetail,
  orderPage,
  orderSummary,
  placedOrder,
  PROVINCES,
  quoteLine,
  quoteOf,
  WARDS,
} from "../src/test/orders-data.mjs";
import { collectErrors, mockCore, problem, sidewaysOverflow, USER } from "./core-mock";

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

type Line = { variant_id: string; quantity: number };

/** The blouse line as the quote prices it: 445.000đ, so the fee shows (free from 799K). */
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

/** The browser's core-api for the checkout: units, quote, and the product the guest cart prices. */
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
  mock.routes["POST /orders"] = () => ({ status: 201, body: placedOrder() });
  return mock;
}

const form = (page: Page) => page.getByRole("form", { name: t.title });
const summary = (page: Page) => page.getByRole("region", { name: t.summary });
const placeButton = (page: Page) => summary(page).getByRole("button", { name: t.placeOrder });

async function fillGuestForm(page: Page) {
  await form(page).getByLabel(t.email, { exact: true }).fill(USER.email);
  await form(page).getByLabel(a.receiver, { exact: true }).fill("Nguyễn Thu Hà");
  await form(page).getByLabel(a.phone, { exact: true }).fill("0912345678");
  await form(page).getByLabel(a.province, { exact: true }).selectOption("01");
  await form(page).getByLabel(a.ward, { exact: true }).selectOption("00001");
  await form(page).getByLabel(a.street, { exact: true }).fill("Số 12, ngõ 90 Linh Đàm");
}

/** "Mua ngay" on S04: the line goes to the bag and the checkout opens with it chosen. */
async function buyNow(page: Page) {
  await page.goto("/products/suong-blouse");
  await page.getByRole("group", { name: vi.product.size }).getByText("M", { exact: true }).click();
  await page.getByRole("button", { name: vi.product.buyNow }).click();
  await expect(page).toHaveURL("/checkout");
  await expect(form(page)).toBeVisible();
}

test("WORD-01: a guest buys now, sees the fee once the ward is chosen and places the order", async ({
  page,
  isMobile,
}) => {
  const mock = await core(page);
  const errors = collectErrors(page);

  await buyNow(page);
  expect(JSON.parse(await page.evaluate(() => sessionStorage.getItem("mirra.checkout") ?? ""))).toEqual({
    variants: [BLOUSE_M],
  });
  // No ward yet: the fee and the total are "—" (S07 states).
  await expect(summary(page)).toContainText("—");
  await expect(page.getByRole("heading", { name: "Đơn hàng (1 sản phẩm)" })).toBeVisible();
  const quotes = () => mock.calls.filter((call) => call.route === "POST /checkout/quote");
  await expect.poll(() => quotes().length).toBe(1);
  expect(quotes()[0].body).toEqual({ lines: [{ variant_id: BLOUSE_M, quantity: 1 }] });

  await expect(form(page).getByRole("radio", { name: /COD/ })).toBeChecked();
  // VietQR is offered since C6 (e2e/payment.spec.ts takes that path); COD stays the default.
  await expect(form(page).getByRole("radio", { name: /VietQR/ })).toBeEnabled();

  await fillGuestForm(page);
  await expect.poll(() => quotes().length).toBe(2);
  expect(quotes()[1].body).toMatchObject({ ward_code: "00001" });
  await expect(summary(page)).toContainText("463.000đ");

  if (isMobile) {
    // M-Checkout: the summary bar sits at the bottom and the chat button rests above it. The
    // button steps aside (translated below the edge) while a field of the long form lies under
    // its resting place, so the resting place is read from its styles, not from where it is.
    const box = await summary(page).boundingBox();
    expect(box && box.y + box.height).toBeGreaterThan(800);
    const bar = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--bottom-bar"),
    );
    expect(Number.parseFloat(bar)).toBeCloseTo(box!.height, 0);
    const chat = page.getByRole("button", { name: vi.chat.launch, exact: true });
    const rest = await chat.evaluate((element) => Number.parseFloat(getComputedStyle(element).bottom));
    expect(rest).toBeGreaterThanOrEqual(box!.height + 16 - 1);
    await expect(summary(page).getByText("463.000đ")).toBeInViewport({ ratio: 1 });
  } else {
    await expect(summary(page)).toContainText("18.000đ");
  }

  await placeButton(page).click();

  await expect(page).toHaveURL(`/checkout/success/${CODE}`);
  const order = mock.calls.find((call) => call.route === "POST /orders")!;
  expect(order.body).toEqual({
    lines: [{ variant_id: BLOUSE_M, quantity: 1 }],
    address: {
      receiver_name: "Nguyễn Thu Hà",
      receiver_phone: "0912345678",
      ward_code: "00001",
      street: "Số 12, ngõ 90 Linh Đàm",
    },
    guest_email: USER.email,
    payment_method: "COD",
    expected_total: 463_000,
  });
  expect(order.key).toMatch(/^[0-9a-f-]{36}$/);
  expect(order.token).toBeNull();
  // The ordered line left the browser's cart; the selection is spent.
  expect(await page.evaluate(() => localStorage.getItem("mirra.cart"))).toBeNull();
  expect(await page.evaluate(() => sessionStorage.getItem("mirra.checkout"))).toBeNull();
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(mock.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("WORD-02: the key is kept for a retry of the same body and renewed when the body changes", async ({
  page,
}) => {
  const mock = await core(page);
  let attempts = 0;
  // A 4xx refusal that changes nothing in the body (the browser logs 5xx answers as errors too,
  // but those are not what this test is about).
  mock.routes["POST /orders"] = () =>
    ++attempts < 3 ? problem(429, "RATE_LIMITED") : { status: 201, body: placedOrder() };
  const errors = collectErrors(page, ["/orders"]);

  await buyNow(page);
  await fillGuestForm(page);
  await expect(summary(page)).toContainText("463.000đ");

  await placeButton(page).click();
  await expect(page.getByRole("alert").filter({ hasText: vi.errors.RATE_LIMITED })).toBeVisible();
  await placeButton(page).click();
  await expect.poll(() => mock.count("POST /orders")).toBe(2);
  const orders = () => mock.calls.filter((call) => call.route === "POST /orders");
  expect(orders()[1].key).toBe(orders()[0].key);

  await form(page).getByLabel(a.street, { exact: true }).fill("Số 13");
  await placeButton(page).click();

  await expect(page).toHaveURL(`/checkout/success/${CODE}`);
  expect(orders()[2].key).not.toBe(orders()[0].key);
  expect(orders()[2].body).toMatchObject({ address: { street: "Số 13" } });
  expect(errors).toEqual([]);
});

test("WORD-03: PRICE_CHANGED re-quotes with a banner; OUT_OF_STOCK marks the line", async ({
  page,
}) => {
  const mock = await core(page);
  let refusal: "PRICE_CHANGED" | "OUT_OF_STOCK" = "PRICE_CHANGED";
  let placed = false;
  mock.routes["POST /orders"] = () => {
    placed = true;
    return refusal === "PRICE_CHANGED"
      ? problem(409, "PRICE_CHANGED")
      : problem(409, "OUT_OF_STOCK", {
          errors: [{ field: "lines.0", message: "insufficient stock" }],
        });
  };
  mock.routes["POST /checkout/quote"] = (body) => {
    const { lines, ward_code } = body as { lines: Line[]; ward_code?: string };
    const quoted = lines.map((line) => blouseLine(line.quantity));
    // After the refusal for stock, the quote says one is left.
    const problems =
      placed && refusal === "OUT_OF_STOCK"
        ? [{ variant_id: BLOUSE_M, code: "OUT_OF_STOCK", available: 1 }]
        : [];
    return { status: 200, body: quoteOf(quoted, ward_code ?? null, problems) };
  };
  collectErrors(page, ["/orders"]);

  await buyNow(page);
  // Two of them, so "Cập nhật giỏ" has something to lower.
  await page.goto("/cart");
  await page.getByRole("article", { name: "Suong Blouse" }).getByRole("button", { name: vi.cart.increase }).click();
  await page.getByRole("button", { name: "Thanh toán (1)" }).click();
  await expect(page).toHaveURL("/checkout");
  await fillGuestForm(page);
  // 2 × 445.000 = 890.000: past the fixture's free-delivery rule (799K), so no fee.
  await expect(summary(page)).toContainText("890.000đ");
  await expect(summary(page)).toContainText(t.free);
  const quotes = () => mock.count("POST /checkout/quote");
  const before = quotes();

  await placeButton(page).click();
  await expect(page.getByRole("alert").filter({ hasText: t.priceChanged })).toBeVisible();
  await expect.poll(quotes).toBeGreaterThan(before);

  refusal = "OUT_OF_STOCK";
  await placeButton(page).click();
  await expect(page.getByRole("alert").filter({ hasText: vi.errors.OUT_OF_STOCK })).toBeVisible();
  const line = page.getByRole("article", { name: "Suong Blouse" });
  await expect(line).toContainText("Chỉ còn 1 — giảm số lượng để đặt hàng");

  await line.getByRole("button", { name: "Cập nhật giỏ: Suong Blouse" }).click();

  await expect(page.getByRole("heading", { name: "Đơn hàng (1 sản phẩm)" })).toBeVisible();
  expect(JSON.parse((await page.evaluate(() => localStorage.getItem("mirra.cart")))!)).toMatchObject({
    lines: [{ variant_id: BLOUSE_M, quantity: 1 }],
  });
  expect(mock.unexpected).toEqual([]);
});

test("WORD-04: the order placed survives a reload and leads the guest to the tracking page", async ({
  page,
}) => {
  const mock = await core(page);
  mock.routes["POST /orders"] = () => ({
    status: 201,
    body: placedOrder({ order_token: "guest-token" }),
  });
  mock.routes[`GET /orders/${CODE}`] = () => ({ status: 200, body: orderDetail(MEDIA) });
  const errors = collectErrors(page);

  await buyNow(page);
  await fillGuestForm(page);
  await expect(summary(page)).toContainText("463.000đ");
  await placeButton(page).click();
  await expect(page).toHaveURL(`/checkout/success/${CODE}`);

  await page.reload();
  await expect(page.getByRole("heading", { name: o.placed.title })).toBeVisible();
  await expect(page.getByText(CODE, { exact: true })).toBeVisible();
  await expect(page.getByText("995.000đ", { exact: true })).toBeVisible();
  await expect(page.getByText(/Thanh toán khi nhận hàng/)).toBeVisible();
  await expect(page.getByText(o.placed.emailHint)).toBeVisible();

  await page.getByRole("link", { name: o.placed.viewOrder }).click();

  await expect(page).toHaveURL(`/orders/${CODE}`);
  await expect(page.getByRole("heading", { name: `Đơn #${CODE}` })).toBeVisible();
  const detail = mock.calls.find((call) => call.route === `GET /orders/${CODE}`)!;
  expect(detail.orderToken).toBe("guest-token");
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(errors).toEqual([]);
});

test("WORD-05: a Customer orders from the bag with a saved address, then finds and cancels the order", async ({
  page,
}) => {
  const mock = await core(page, true);
  const cart = { items: [blouseLine()], subtotal: 445_000 };
  let detail = orderDetail(MEDIA);
  mock.routes["GET /cart"] = () => ({ status: 200, body: cart });
  mock.routes["GET /me/addresses"] = () => ({
    status: 200,
    body: {
      items: [
        {
          id: "a-1",
          receiver_name: "Nguyễn Thu Hà",
          phone: "0912345678",
          province_code: "01",
          province_name: "Thành phố Hà Nội",
          ward_code: "00001",
          ward_name: "Phường Hoàng Liệt",
          street: "Số 12, ngõ 90 Linh Đàm",
          is_default: true,
        },
      ],
    },
  });
  mock.routes["GET /orders"] = (_body, url) =>
    url?.searchParams.get("status") === "CANCELLED"
      ? { status: 200, body: orderPage([], 1, 10, 0) }
      : {
          status: 200,
          body: orderPage(
            [
              orderSummary(MEDIA),
              orderSummary(MEDIA, { id: "o-2", code: "2611300001", status: "DELIVERED" }),
            ],
            1,
            10,
            2,
          ),
        };
  mock.routes[`GET /orders/${CODE}`] = () => ({ status: 200, body: detail });
  mock.routes[`POST /orders/${CODE}/cancel`] = () => {
    detail = orderDetail(MEDIA, {
      status: "CANCELLED",
      can_cancel: false,
      history: [
        ...detail.history,
        { status: "CANCELLED", created_at: "2026-12-03T08:00:00Z", note: "Đặt nhầm" },
      ],
    });
    return { status: 204 };
  };
  const errors = collectErrors(page);

  await page.goto("/cart");
  await page.getByRole("button", { name: "Thanh toán (1)" }).click();
  await expect(page).toHaveURL("/checkout");
  // Signed in: no e-mail field; the default address is picked and quoted.
  await expect(form(page).getByLabel(t.email)).toHaveCount(0);
  await expect(form(page).getByRole("radio", { name: /Nguyễn Thu Hà/ })).toBeChecked();
  await expect(summary(page)).toContainText("463.000đ");

  await placeButton(page).click();
  await expect(page).toHaveURL(`/checkout/success/${CODE}`);
  const order = mock.calls.find((call) => call.route === "POST /orders")!;
  expect(order.token).toMatch(/^access-/);
  expect(order.body).toMatchObject({
    address: { receiver_name: "Nguyễn Thu Hà", ward_code: "00001" },
    payment_method: "COD",
    expected_total: 463_000,
  });
  expect((order.body as { guest_email?: string }).guest_email).toBeUndefined();
  expect(mock.count("POST /me/addresses")).toBe(0);

  await page.getByRole("link", { name: o.placed.myOrders }).click();
  await expect(page).toHaveURL(`/account/orders/${CODE}`);
  await expect(page.getByRole("heading", { name: `Đơn #${CODE}` })).toBeVisible();
  await expect(page.getByText("Chờ xác nhận").first()).toBeVisible();

  // S17 from the account menu, with its tabs.
  await page.getByRole("link", { name: o.backToList }).click();
  await expect(page).toHaveURL("/account/orders");
  const list = page.getByRole("list", { name: o.list });
  await expect(list.getByRole("article")).toHaveCount(2);
  await expect(list.getByRole("article").first()).toContainText(`Đơn #${CODE}`);
  await page.getByRole("navigation", { name: o.tabs }).getByRole("link", { name: "Đã hủy" }).click();
  await expect(page).toHaveURL("/account/orders?status=CANCELLED");
  await expect(page.getByText(o.emptyFiltered)).toBeVisible();
  await page.getByRole("navigation", { name: o.tabs }).getByRole("link", { name: o.all }).click();
  await list.getByRole("link", { name: `Xem chi tiết đơn ${CODE}` }).click();

  // S18: cancel with a reason chip.
  await page.getByRole("button", { name: o.cancel.action }).click();
  const dialog = page.getByRole("alertdialog", { name: o.cancel.title });
  await dialog.getByRole("radio", { name: o.cancel.wrongOrder }).check();
  await dialog.getByRole("button", { name: o.cancel.confirm }).click();

  await expect(page.getByText(o.cancel.done)).toBeVisible();
  await expect(page.getByText("Đã hủy").first()).toBeVisible();
  await expect(page.getByText("Ghi chú: Đặt nhầm")).toBeVisible();
  expect(mock.calls.find((call) => call.route === `POST /orders/${CODE}/cancel`)?.body).toEqual({
    reason: "Đặt nhầm",
  });
  await expect(page.getByRole("button", { name: o.cancel.action })).toHaveCount(0);
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(mock.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("WORD-06: the guest's link keeps its token in the tab, and an expired one asks for the e-mail", async ({
  page,
}) => {
  const mock = await core(page);
  let expired = false;
  mock.routes[`GET /orders/${CODE}`] = () =>
    expired ? problem(410, "ORDER_TOKEN_EXPIRED") : { status: 200, body: orderDetail(MEDIA) };
  mock.routes[`POST /orders/${CODE}/tracking-link`] = () => ({ status: 202 });
  const errors = collectErrors(page, [`/orders/${CODE}`]);

  await page.goto(`/orders/${CODE}?token=link-token`);

  await expect(page.getByRole("heading", { name: `Đơn #${CODE}` })).toBeVisible();
  // The token is out of the address and in the tab's storage.
  await expect(page).toHaveURL(`/orders/${CODE}`);
  expect(await page.evaluate((code) => sessionStorage.getItem(`mirra.order_token.${code}`), CODE)).toBe(
    "link-token",
  );
  const detail = mock.calls.find((call) => call.route === `GET /orders/${CODE}`)!;
  expect(detail.orderToken).toBe("link-token");
  expect(detail.token).toBeNull();
  await expect(page.getByText("Nguyễn Thu Hà · 0912345678")).toBeVisible();
  await expect(page.getByRole("button", { name: o.cancel.action })).toBeVisible();

  // A reload asks with the kept token, no address needed.
  await page.reload();
  await expect(page.getByRole("heading", { name: `Đơn #${CODE}` })).toBeVisible();
  expect(mock.calls.filter((call) => call.route === `GET /orders/${CODE}`).at(-1)?.orderToken).toBe(
    "link-token",
  );

  expired = true;
  await page.reload();
  await expect(page.getByText(o.track.expired)).toBeVisible();
  const resend = page.getByRole("form", { name: o.track.resendTitle });
  await resend.getByLabel(o.track.email, { exact: true }).fill(USER.email);
  await resend.getByRole("button", { name: o.track.resend }).click();

  await expect(page.getByText(o.track.resent)).toBeVisible();
  expect(mock.calls.find((call) => call.route === `POST /orders/${CODE}/tracking-link`)?.body).toEqual({
    email: USER.email,
  });
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(errors).toEqual([]);
});

test("WORD-06b: a signed-in Customer who opens a tracking link without a token lands in the account", async ({
  page,
}) => {
  const mock = await core(page, true);
  mock.routes[`GET /orders/${CODE}`] = () => ({ status: 200, body: orderDetail(MEDIA) });

  await page.goto(`/orders/${CODE}`);

  await expect(page).toHaveURL(`/account/orders/${CODE}`);
  await expect(page.getByRole("heading", { name: `Đơn #${CODE}` })).toBeVisible();
  expect(mock.calls.find((call) => call.route === `GET /orders/${CODE}`)?.token).toMatch(/^access-/);
});
