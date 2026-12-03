// WPAC-07: the cart in the browser (S04 adding, S05 mini-cart, S06 and M-Cart), desktop and
// 390 px: a guest's cart kept in the browser, its merge after a sign-in, and a Customer's cart
// on core-api. Pages rendered on the server read e2e/stub-core.mjs; the browser's own requests
// are mocked.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { buildCatalog } from "../src/test/catalog-data.mjs";
import { collectErrors, mockCore, sidewaysOverflow, USER } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const STUB = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}`;
const CATALOG = buildCatalog(`${STUB}/media`);
const dress = CATALOG.find((product) => product.slug === "linh-lan-dress")!;
const variantId = (color: string, size: string) =>
  dress.variants.find((item) => item.color === color && item.size === size)!.id;
const KEM_M = variantId("Kem", "M");
const KEM_S = variantId("Kem", "S"); // 2 left

let errors: string[];

async function core(page: Page, signedIn = false) {
  const mock = await mockCore(page, signedIn);
  mock.routes["GET /products/linh-lan-dress"] = () => ({ status: 200, body: dress });
  errors = collectErrors(page);
  return mock;
}

const serverLine = (change: Record<string, unknown> = {}): Record<string, unknown> => ({
  variant_id: KEM_M,
  product_id: dress.id,
  product_slug: dress.slug,
  product_name: dress.name,
  color: "Kem",
  size: "M",
  quantity: 1,
  unit_price: 995_000,
  original_price: 995_000,
  thumbnail_url: `${STUB}/media/linh-lan-dress/0-0.svg`,
  in_stock: true,
  available: null,
  purchasable: true,
  ...change,
});

const cartButton = (page: Page) =>
  page.getByRole("banner").getByRole("button", { name: /^Giỏ hàng,/ });
const miniCart = (page: Page) => page.getByRole("dialog", { name: /^Giỏ hàng \(/ });
const line = (page: Page, name: string) => page.getByRole("main").getByRole("article", { name });

async function addFromProductPage(page: Page, size: string, more = 0) {
  await page.goto("/products/linh-lan-dress");
  await page.getByRole("group", { name: vi.product.size }).getByText(size, { exact: true }).click();
  const stepper = page.getByRole("group", { name: vi.product.quantity, exact: true });
  for (let index = 0; index < more; index += 1) {
    await stepper.getByRole("button", { name: vi.cart.increase }).click();
  }
  await page.getByRole("button", { name: vi.product.addToCart }).click();
}

async function expectClean(page: Page) {
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(errors).toEqual([]);
}

test("a guest adds to the browser's cart, sees the mini-cart and the cart screen", async ({
  page,
}) => {
  const mock = await core(page);

  await addFromProductPage(page, "M", 1);

  await expect(miniCart(page)).toBeVisible();
  await expect(miniCart(page).getByRole("status")).toHaveText(
    "Đã thêm Linh Lan Dress · Kem · M",
  );
  await expect(miniCart(page).getByText("Tạm tính (2 sản phẩm)")).toBeVisible();
  await expect(miniCart(page).getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
  await expectClean(page);

  await miniCart(page).getByRole("link", { name: vi.cart.view }).click();
  await expect(page).toHaveURL("/cart");
  await expect(page.getByRole("heading", { name: "Giỏ hàng (1)" })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Chọn tất cả (1/1)" })).toBeChecked();
  await expect(page.getByRole("region", { name: vi.cart.summary })).toContainText("1.990.000đ");
  await expect(page.getByRole("button", { name: "Thanh toán (1)" })).toBeEnabled();
  await expectClean(page);

  // Kept in the browser: a reload finds it, priced again from the catalog.
  await page.reload();
  await expect(line(page, "Linh Lan Dress")).toBeVisible();
  expect(mock.calls.some((call) => call.route.startsWith("PUT"))).toBe(false);

  await line(page, "Linh Lan Dress")
    .getByRole("button", { name: "Xóa Linh Lan Dress khỏi giỏ" })
    .click();
  await expect(page.getByText(vi.cart.emptyTitle)).toBeVisible();
  await expect(cartButton(page)).toHaveAccessibleName("Giỏ hàng, chưa có sản phẩm");
  await expectClean(page);
});

test("a guest cannot add more than the stock", async ({ page }) => {
  await core(page);

  await addFromProductPage(page, "S", 2);

  // In the page: Next's route announcer is an alert too.
  await expect(page.getByRole("main").getByRole("alert")).toHaveText(vi.errors.OUT_OF_STOCK);
  await expect(miniCart(page)).toHaveCount(0);
});

test("signing in takes the browser's cart into the account, once", async ({ page }) => {
  const mock = await core(page);
  let merged = false;
  mock.routes["POST /cart/merge"] = () => {
    merged = true;
    return {
      status: 200,
      body: { items: [serverLine({ quantity: 2 })], subtotal: 1_990_000, skipped: [] },
    };
  };
  mock.routes["GET /cart"] = () => ({
    status: 200,
    body: merged
      ? { items: [serverLine({ quantity: 2 })], subtotal: 1_990_000 }
      : { items: [], subtotal: 0 },
  });
  await addFromProductPage(page, "M", 1);
  await expect(miniCart(page)).toBeVisible();
  await page.keyboard.press("Escape");

  await page.goto("/login");
  await page.getByLabel(vi.auth.fields.email, { exact: true }).fill(USER.email);
  await page.getByLabel(vi.auth.fields.password, { exact: true }).fill("matkhau12");
  await page.getByRole("main").getByRole("button", { name: vi.login.submit }).click();

  await expect(page).toHaveURL("/");
  await expect(cartButton(page)).toHaveAccessibleName("Giỏ hàng, 1 sản phẩm");
  const merge = mock.calls.filter((call) => call.route === "POST /cart/merge");
  expect(merge).toHaveLength(1);
  expect(merge[0].body).toEqual({ lines: [{ variant_id: KEM_M, quantity: 2 }] });
  expect(merge[0].token).toMatch(/^access-/);
  expect(await page.evaluate(() => localStorage.getItem("mirra.cart"))).toBeNull();

  await page.reload();
  await expect(cartButton(page)).toHaveAccessibleName("Giỏ hàng, 1 sản phẩm");
  expect(mock.count("POST /cart/merge")).toBe(1);
  await expectClean(page);
});

test("a Customer's cart warns about stock, refuses nothing it should not, and fits a phone", async ({
  page,
  isMobile,
}) => {
  const mock = await core(page, true);
  let cart = {
    items: [
      serverLine({ variant_id: KEM_S, size: "S", quantity: 3, in_stock: false, available: 2 }),
      serverLine(),
    ],
    subtotal: 3 * 995_000 + 995_000,
  };
  mock.routes["GET /cart"] = () => ({ status: 200, body: cart });
  mock.routes[`PUT /cart/items/${KEM_S}`] = (body) => {
    const quantity = (body as { quantity: number }).quantity;
    cart = {
      ...cart,
      items: [
        { ...cart.items[0], quantity, in_stock: quantity <= 2, available: quantity <= 2 ? null : 2 },
        cart.items[1],
      ],
    };
    return { status: 200, body: cart };
  };
  await page.goto("/cart");

  const low = line(page, "Linh Lan Dress").first();
  await expect(low).toContainText("Chỉ còn 2 sản phẩm Kem · S — giảm số lượng để đặt hàng");
  await expect(low.getByRole("checkbox")).toBeDisabled();
  await expect(page.getByRole("checkbox", { name: "Chọn tất cả (1/2)" })).toBeChecked();

  await low.getByRole("button", { name: vi.cart.decrease }).click();
  await expect(page.getByRole("checkbox", { name: "Chọn tất cả (2/2)" })).toBeChecked();
  expect(mock.calls.find((call) => call.route.startsWith("PUT"))?.body).toEqual({ quantity: 2 });

  const summary = page.getByRole("region", { name: vi.cart.summary });
  await expect(summary).toContainText("Tạm tính (3 sản phẩm)");
  if (isMobile) {
    // M-Cart: the summary stays at the bottom of the screen.
    const box = await summary.boundingBox();
    expect(box && box.y + box.height).toBeGreaterThan(800);
    // The floating chat button stands above it: the amount stays readable.
    const chat = await page
      .getByRole("button", { name: vi.chat.launch, exact: true })
      .boundingBox();
    expect(chat!.y + chat!.height).toBeLessThanOrEqual(box!.y + 1);
    // The total line is hidden on phones; the subtotal is the amount shown.
    await expect(summary.getByText("2.985.000đ").first()).toBeVisible();
    await expect(summary.getByText("2.985.000đ").first()).toBeInViewport({ ratio: 1 });
  }
  await expect(page.getByRole("button", { name: vi.cart.askButton })).toBeVisible();
  expect(mock.unexpected).toEqual([]);
  await expectClean(page);
});

test("staff see no cart", async ({ page }) => {
  const mock = await core(page, true);
  mock.user.role = "STAFF";

  await page.goto("/products/linh-lan-dress");

  await expect(page.getByRole("banner").getByRole("button", { name: USER.full_name })).toBeVisible();
  await expect(cartButton(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: vi.product.addToCart })).toHaveCount(0);
  // The related cards keep their swatches, but have no sizes to add with.
  await expect(page.getByRole("group", { name: /^Màu của/ }).first()).toBeAttached();
  await expect(page.getByRole("group", { name: /^Chọn size/ })).toHaveCount(0);
  expect(mock.calls.some((call) => call.route.includes("/cart"))).toBe(false);
});
