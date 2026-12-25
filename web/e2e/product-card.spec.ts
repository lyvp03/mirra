// WCAT-01 in the browser: the swatches and the hover bar of a product card, desktop and 390 px.
// Pages rendered on the server read e2e/stub-core.mjs; the browser's own requests are mocked.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { buildCatalog, queryProducts } from "../src/test/catalog-data.mjs";
import { collectErrors, mockCore } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const STUB = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}`;
const CATALOG = buildCatalog(`${STUB}/media`);
const dress = CATALOG.find((product) => product.slug === "linh-lan-dress")!;
const KEM_M = dress.variants.find((item) => item.color === "Kem" && item.size === "M")!.id;

let errors: string[];

test.beforeEach(async ({ page }) => {
  const core = await mockCore(page); // a guest
  core.routes["GET /products"] = (_body, url) => ({
    status: 200,
    body: queryProducts(CATALOG, url!.searchParams),
  });
  // A guest's quick add checks the stock against the product page.
  core.routes["GET /products/linh-lan-dress"] = () => ({ status: 200, body: dress });
  errors = collectErrors(page);
});

const of = (text: string, name: string) => text.replace("{name}", name);
const card = (page: Page) =>
  page
    .getByRole("main")
    .getByRole("article")
    .filter({ has: page.getByRole("link", { name: "Linh Lan Dress", exact: true }) });
const swatches = (page: Page) =>
  card(page).getByRole("group", { name: of(vi.catalog.colorsOf, "Linh Lan Dress") });
const sizes = (page: Page) =>
  card(page).getByRole("group", { name: of(vi.catalog.sizesOf, "Linh Lan Dress") });
const bar = (page: Page) => sizes(page).locator("xpath=..");
/** The photo in front: once the mouse has been on it, every photo of the colour is stacked there. */
const photo = (page: Page) => card(page).locator("img.z-\\[1\\]");
const link = (page: Page) => card(page).getByRole("link", { name: "Linh Lan Dress", exact: true });

test("every card shows its colours; a swatch switches the photo and where the card leads", async ({
  page,
}) => {
  await page.goto("/products?category=dam-vay-lien");

  const dots = swatches(page).getByRole("button");
  await expect(dots).toHaveCount(3);
  await expect(dots.nth(0)).toHaveAccessibleName("Kem");
  await expect(dots.nth(0)).toHaveAttribute("aria-pressed", "true");
  await expect(dots.nth(2)).toHaveAccessibleName(`Xanh navy, ${vi.product.soldOut}`);
  await expect(photo(page)).toHaveAttribute("src", /linh-lan-dress\/0-0/);

  await dots.nth(1).click(); // Đen

  await expect(photo(page)).toHaveAttribute("src", /linh-lan-dress\/1-0/);
  await expect(link(page)).toHaveAttribute("href", /\/products\/linh-lan-dress\?color=/);
  await expect(dots.nth(1)).toHaveAttribute("aria-pressed", "true");
  await expect(page).toHaveURL(/category=dam-vay-lien$/); // still on the list

  await link(page).click();
  await expect(page.getByRole("heading", { level: 1, name: "Linh Lan Dress" })).toBeVisible();
  await expect(page.getByRole("radio", { name: /^Đen/ })).toBeChecked();
  expect(errors).toEqual([]);
});

test("the hover bar adds a size to the bag and pages through the photos", async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, "a pointer that hovers");
  // While the mouse is on the photo the photos take turns: the page's clock is held, so that only
  // an arrow changes the one in front.
  await page.clock.install();
  await page.goto("/products?category=dam-vay-lien");
  await expect(bar(page)).toHaveCSS("opacity", "0");
  await expect(photo(page)).toHaveAttribute("src", /linh-lan-dress\/0-0/);
  await page.clock.pauseAt(Date.now() + 10_000);

  await card(page).hover();

  await expect(bar(page)).toHaveCSS("opacity", "1");
  await expect(sizes(page).getByRole("button", { name: `L, ${vi.product.soldOut}` })).toBeDisabled();
  // The bar lies over the photo, never over the name.
  const [photoBox, barBox, nameBox] = await Promise.all([
    photo(page).boundingBox(),
    bar(page).boundingBox(),
    link(page).boundingBox(),
  ]);
  expect(barBox!.y + barBox!.height).toBeLessThanOrEqual(photoBox!.y + photoBox!.height + 1);
  expect(barBox!.y + barBox!.height).toBeLessThanOrEqual(nameBox!.y);

  // The next photo comes by itself as soon as it has loaded; the arrows lead on from there.
  await expect(photo(page)).toHaveAttribute("src", /linh-lan-dress\/0-1/);
  await card(page).getByRole("button", { name: vi.catalog.nextPhoto }).click();
  await expect(photo(page)).toHaveAttribute("src", /linh-lan-dress\/0-0/);
  await card(page).getByRole("button", { name: vi.catalog.previousPhoto }).click();
  await expect(photo(page)).toHaveAttribute("src", /linh-lan-dress\/0-1/);
  await page.clock.resume();

  await sizes(page).getByRole("button", { name: "M", exact: true }).click();

  const miniCart = page.getByRole("dialog", { name: /^Giỏ hàng \(/ });
  await expect(miniCart).toBeVisible();
  await expect(miniCart.getByRole("status")).toHaveText("Đã thêm Linh Lan Dress · Kem · M");
  expect(JSON.parse((await page.evaluate(() => localStorage.getItem("mirra.cart")))!)).toEqual({
    lines: [{ variant_id: KEM_M, product_slug: "linh-lan-dress", quantity: 1 }],
    merge_key: null,
  });
  await expect(page).toHaveURL(/category=dam-vay-lien$/);
  expect(errors).toEqual([]);
});

test("the bag button without a size points at the sizes", async ({ page, isMobile }) => {
  test.skip(isMobile, "a pointer that hovers");
  await page.goto("/products?category=dam-vay-lien");
  await card(page).hover();

  await card(page).getByRole("button", { name: of(vi.catalog.addToCart, "Linh Lan Dress") }).click();

  await expect(card(page).getByRole("alert")).toHaveText(vi.product.pickSize);
  await expect(sizes(page).getByRole("button", { name: "S", exact: true })).toBeFocused();
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("the keyboard reaches the link first, then the swatches and the bar", async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, "a keyboard");
  await page.goto("/products?category=dam-vay-lien");
  await expect(bar(page)).toHaveCSS("opacity", "0");

  await link(page).focus();
  await page.keyboard.press("Tab");

  await expect(swatches(page).getByRole("button", { name: "Kem" })).toBeFocused();
  await expect(bar(page)).toHaveCSS("opacity", "1");
  for (let step = 0; step < 5; step += 1) await page.keyboard.press("Tab"); // Đen, navy, 2 arrows, S
  await expect(sizes(page).getByRole("button", { name: "S", exact: true })).toBeFocused();
  await page.keyboard.press("Tab"); // M: L is sold out and skipped
  await page.keyboard.press("Tab");
  await expect(
    card(page).getByRole("button", { name: of(vi.catalog.addToCart, "Linh Lan Dress") }),
  ).toBeFocused();
});

test("a touch screen gets the swatches but no bar, and a tap opens the product", async ({
  page,
  isMobile,
}) => {
  test.skip(!isMobile, "a touch screen");
  await page.goto("/products?category=dam-vay-lien");

  await swatches(page).getByRole("button", { name: "Đen" }).tap();
  await expect(photo(page)).toHaveAttribute("src", /linh-lan-dress\/1-0/);
  await expect(bar(page)).toHaveCSS("opacity", "0");
  await expect(bar(page)).toHaveCSS("pointer-events", "none");

  // The link covers the photo on purpose, so the tap goes to the point, not the element.
  const box = (await photo(page).boundingBox())!;
  await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);

  await expect(page).toHaveURL(/\/products\/linh-lan-dress\?color=/);
  await expect(page.getByRole("radio", { name: /^Đen/ })).toBeChecked();
  expect(errors).toEqual([]);
});
