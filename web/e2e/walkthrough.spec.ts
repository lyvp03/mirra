// The fixes of the click test of the catalog and account screens, in the browser (desktop and
// 390 px). Server-rendered pages read e2e/stub-core.mjs; the browser's own requests are mocked.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { buildCatalog, queryProducts } from "../src/test/catalog-data.mjs";
import { collectErrors, mockCore, sidewaysOverflow } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const STUB = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}`;

test.beforeEach(async ({ page }) => {
  const core = await mockCore(page); // a guest
  core.routes["GET /products"] = (_body, url) => ({
    status: 200,
    body: queryProducts(buildCatalog(`${STUB}/media`), url!.searchParams),
  });
});

const field = (page: Page, name: string) => page.getByLabel(name, { exact: true });

test("an empty submit brings the first wrong field into view", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 520 });
  await page.goto("/register");
  await page.getByRole("button", { name: vi.register.submit, exact: true }).scrollIntoViewIfNeeded();

  await page.getByRole("button", { name: vi.register.submit, exact: true }).click();

  await expect(field(page, vi.auth.fields.fullName)).toBeFocused();
  await expect(field(page, vi.auth.fields.fullName)).toBeInViewport({ ratio: 1 });
  await expect(page.getByText(vi.auth.validation.fullNameRequired)).toBeInViewport();
});

test("signing in with a wrong password shows the message in view", async ({ page }) => {
  const core = await mockCore(page);
  core.routes["POST /auth/login"] = () => ({
    status: 401,
    body: { code: "INVALID_CREDENTIALS", status: 401, attempts_remaining: 2 },
  });
  await page.setViewportSize({ width: 1280, height: 520 });
  await page.goto("/login");
  await field(page, vi.auth.fields.email).fill("thuha.ng@gmail.com");
  await field(page, vi.auth.fields.password).fill("matkhau12");

  await page.getByRole("button", { name: vi.login.submit, exact: true }).click();

  await expect(field(page, vi.auth.fields.password)).toBeFocused();
  await expect(page.getByText(/Còn 2 lần thử/)).toBeInViewport();
});

test("a long search word wraps instead of widening the page", async ({ page }) => {
  const word = "a".repeat(90);
  const errors = collectErrors(page);

  await page.goto(`/products?q=${word}`);

  await expect(page.getByRole("heading", { level: 1 })).toContainText(word);
  await expect(page.getByRole("heading", { name: vi.list.empty.title })).toBeVisible();
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);

  await page.getByRole("button", { name: vi.search.open }).click();
  await page.getByRole("searchbox", { name: vi.search.field }).fill(word.slice(0, 60));
  await expect(page.getByRole("status").filter({ hasText: "0 kết quả" })).toBeVisible();
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(errors).toEqual([]);
});

test("the sale page stays on sale when everything else is removed", async ({ page }) => {
  await page.goto("/products?on_sale=true&size=M");

  await expect(page.getByRole("heading", { level: 1, name: vi.list.sale })).toBeVisible();
  await expect(page.getByRole("button", { name: "Bỏ lọc Đang giảm giá" })).toHaveCount(0);
  await page.getByRole("button", { name: vi.list.clearAll }).click();

  await expect(page).toHaveURL(/\/products\?on_sale=true$/);
  await expect(page.getByRole("heading", { level: 1, name: vi.list.sale })).toBeVisible();
});

test("the filter drawer clears like the chip row does", async ({ page, isMobile }) => {
  await page.goto("/products?category=quan&size=M&sort=price");

  await page
    .getByRole("button", { name: isMobile ? /^Lọc/ : vi.list.allFilters, exact: !isMobile })
    .click();
  await page
    .getByRole("dialog", { name: vi.filters.title })
    .getByRole("button", { name: vi.filters.clear })
    .click();

  await expect(page).toHaveURL(/\/products\?category=quan&sort=price$/);
});

test("a colour filter shows that colour on the card and on the product page", async ({ page }) => {
  await page.goto("/products?color=Đen&category=dam-vay-lien");

  const link = page.getByRole("main").getByRole("link", { name: "Linh Lan Dress", exact: true });
  await expect(link).toHaveAttribute("href", /^\/products\/linh-lan-dress\?color=/);
  const card = link.locator("xpath=ancestor::article");
  await expect(card.locator("img")).toHaveAttribute("src", /linh-lan-dress\/1-0/);
  // The card's swatch of that colour is the chosen one; another swatch wins over the filter.
  await expect(card.getByRole("button", { name: "Đen", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await card.getByRole("button", { name: "Kem", exact: true }).click();
  await expect(card.locator("img")).toHaveAttribute("src", /linh-lan-dress\/0-0/);
  await expect(link).toHaveAttribute("href", /\?color=Kem$/);
  await card.getByRole("button", { name: "Đen", exact: true }).click();
  await expect(card.locator("img")).toHaveAttribute("src", /linh-lan-dress\/1-0/);

  await link.click();

  await expect(page.getByRole("radio", { name: /^Đen/ })).toBeChecked();
  await expect(page.getByRole("img", { name: /^Linh Lan Dress, ảnh 1/ })).toHaveAttribute(
    "src",
    /linh-lan-dress\/1-0/,
  );
});

test("a photo of the product page is never taller than the window", async ({ page, isMobile }) => {
  test.skip(isMobile, "the desktop gallery");
  await page.setViewportSize({ width: 1280, height: 620 });
  await page.goto("/products/linh-lan-dress");
  const fits = async (name: RegExp) => {
    const box = await page.getByRole("img", { name }).boundingBox();
    expect(box!.height).toBeLessThanOrEqual(620 - 100);
    expect(box!.width / box!.height).toBeCloseTo(0.8, 1);
  };

  // One photo at a time (ADR 0037): the arrow brings the next one in its place.
  await fits(/^Linh Lan Dress, ảnh 1 \//);
  // The first of the page: the cards of related products have arrows of the same name.
  await page.getByRole("button", { name: vi.product.nextPhoto, exact: true }).first().click();
  await expect(page.getByRole("img", { name: /^Linh Lan Dress, ảnh 1 \// })).toHaveCount(0);
  await fits(/^Linh Lan Dress, ảnh 2 \//);

  // A colour with one photo (the black one) has the same limit.
  await page.getByRole("radio", { name: /^Đen/ }).check({ force: true });
  await expect(page.getByRole("img", { name: "Linh Lan Dress, ảnh 1 / 1", exact: true })).toBeVisible();
  await fits(/^Linh Lan Dress, ảnh 1 \/ 1$/);
});

test("the page has an icon", async ({ page, request }) => {
  await page.goto("/");

  const href = await page.locator("link[rel~='icon']").first().getAttribute("href");

  expect(href).toMatch(/icon\.svg/);
  const icon = await request.get(href!);
  expect(icon.status()).toBe(200);
  expect(icon.headers()["content-type"]).toContain("image/svg+xml");
});
