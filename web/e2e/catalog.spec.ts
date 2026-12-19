// WCAT-05: the catalog screens (S01-S04b) in the browser, desktop and 390 px. Pages rendered on
// the server read e2e/stub-core.mjs; the browser's own requests are mocked.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { BROKEN_SEARCH, buildCatalog, queryProducts } from "../src/test/catalog-data.mjs";
import { collectErrors, mockCore, sidewaysOverflow } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const STUB = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}`;
const ALL = buildCatalog(`${STUB}/media`).length;

let errors: string[];

test.beforeEach(async ({ page }) => {
  const core = await mockCore(page); // a guest
  core.routes["GET /products"] = (_body, url) => ({
    status: 200,
    body: queryProducts(buildCatalog(`${STUB}/media`), url!.searchParams),
  });
  errors = collectErrors(page);
});

const heading = (page: Page, name: string) =>
  page.getByRole("heading", { level: 1, name, exact: true });
const cards = (page: Page) => page.getByRole("main").getByRole("article");
const card = (page: Page, name: string) =>
  page.getByRole("main").getByRole("link", { name, exact: true });
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const dialog = (page: Page, name: string) => page.getByRole("dialog", { name });
const query = (page: Page) => Object.fromEntries(new URL(page.url()).searchParams);

/** Waits for every photo on the screen and checks that it arrived. */
async function photosLoaded(page: Page) {
  // The product page holds the photos twice, the strip of phones hidden on a wide window.
  const first = page.getByRole("main").locator("img").filter({ visible: true }).first();
  await expect(first).toBeVisible();
  await expect
    .poll(() =>
      page.evaluate(() =>
        [...document.querySelectorAll("main img")]
          .filter((image) => {
            const box = image.getBoundingClientRect();
            return box.width > 0 && box.top < innerHeight && box.bottom > 0 && box.left < innerWidth;
          })
          .filter((image) => !(image as HTMLImageElement).naturalWidth).length,
      ),
    )
    .toBe(0);
}

async function expectClean(page: Page) {
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(errors).toEqual([]);
}

test("the home page shows the new products and the categories", async ({ page, request }) => {
  await page.goto("/");

  await expect(heading(page, vi.home.hero.title)).toBeVisible();
  const sections = page.getByRole("main").getByRole("heading", { level: 2 });
  await expect(sections).toHaveText([
    vi.home.new,
    "Đầm & váy liền",
    vi.home.tops,
    "Áo khoác",
    "Túi xách",
    "Chân váy",
    "Quần",
  ]);
  await expect(card(page, "Linh Lan Dress").first()).toBeVisible();
  await photosLoaded(page);
  await expectClean(page);

  // Every link on the page leads somewhere.
  const links = await page
    .locator("a[href^='/']")
    .evaluateAll((all) => [...new Set(all.map((link) => link.getAttribute("href")!))]);
  expect(links.length).toBeGreaterThan(10);
  for (const link of links) expect((await request.get(link)).status(), link).toBe(200);
});

test("the header menu opens the tops and the sale", async ({ page, isMobile }) => {
  await page.goto("/");
  const go = async (name: string) => {
    if (isMobile) await button(page, vi.shop.nav.open).click();
    await page
      .getByRole("navigation", { name: vi.shop.nav.label })
      .getByRole("link", { name, exact: true })
      .click();
  };

  await go(vi.shop.nav.tops);

  await expect(heading(page, vi.list.tops)).toBeVisible();
  expect(query(page).category).toBe("ao-so-mi-ao-kieu,ao-thun-croptop,ao-len-cardigan");
  await expect(cards(page)).toHaveCount(3);

  await go(vi.shop.nav.sale);

  await expect(heading(page, vi.list.sale)).toBeVisible();
  await expect(cards(page)).toHaveCount(3);
  await expect(page.getByText("-31%").first()).toBeVisible();
  await expectClean(page);
});

test("filters and the order live in the address, and back returns", async ({ page, isMobile }) => {
  await page.goto("/products?category=dam-vay-lien");
  await expect(heading(page, "Đầm & váy liền")).toBeVisible();
  // Inside main: while the list streams in, Next keeps a hidden copy of it under body.
  const count = (n: number) => page.getByRole("main").getByText(`${n} sản phẩm`, { exact: true });
  await expect(count(30)).toBeVisible();
  await expect(cards(page)).toHaveCount(24);
  await photosLoaded(page);

  const opener = page.getByRole("button", {
    name: isMobile ? vi.list.filter : vi.list.allFilters,
    exact: true,
  });
  await opener.click();
  const drawer = dialog(page, vi.filters.title);
  await drawer.getByLabel("Đen", { exact: true }).check();
  await drawer.getByText("M", { exact: true }).click(); // the box around a hidden radio
  await expect(drawer.getByRole("radio", { name: "M", exact: true })).toBeChecked();
  await drawer.getByRole("slider", { name: vi.filters.priceMax }).press("ArrowLeft");
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  await drawer.getByRole("button", { name: vi.filters.apply }).click();

  await expect(drawer).toBeHidden();
  // Black in M: the silk dress; the other black M is sold out for the first dress.
  await expect(count(2)).toBeVisible();
  expect(query(page)).toEqual({
    category: "dam-vay-lien",
    color: "Đen",
    size: "M",
    price_max: "1950000",
  });
  await expect(page.getByRole("button", { name: /^Lọc \(3\)$|^Tất cả bộ lọc$/ })).toBeFocused();

  await button(page, "Bỏ lọc Size: M").click();
  await expect.poll(() => query(page).size).toBeUndefined();

  await page.goBack();
  await expect(button(page, "Bỏ lọc Size: M")).toBeVisible();
  await page.goBack();
  await expect(count(30)).toBeVisible();
  expect(query(page)).toEqual({ category: "dam-vay-lien" });

  await page.getByRole("combobox", { name: vi.list.sortLabel }).selectOption("price");
  await expect(cards(page).first()).toContainText("649.000đ");
  expect(query(page).sort).toBe("price");

  // A shared address shows the same list.
  await page.reload();
  await expect(cards(page).first()).toContainText("649.000đ");
  await expect(page.getByRole("combobox", { name: vi.list.sortLabel })).toHaveValue("price");
  await expectClean(page);
});

test("loading more keeps the place, also after visiting a product", async ({ page }) => {
  await page.goto("/products");
  await expect(cards(page)).toHaveCount(24);
  const more = page.getByRole("link", { name: vi.list.more });
  await more.scrollIntoViewIfNeeded();
  const before = await page.evaluate(() => scrollY);

  await more.click();

  await expect(cards(page)).toHaveCount(ALL);
  expect(query(page)).toEqual({ page: "2" });
  expect(await page.evaluate(() => scrollY)).toBeGreaterThanOrEqual(before - 50);
  await expect(more).toHaveCount(0);

  await card(page, "Dress 28").click();
  await expect(heading(page, "Dress 28")).toBeVisible();
  await page.goBack();
  await expect(cards(page)).toHaveCount(ALL);
  await expectClean(page);
});

test("the wide list switches between six and four columns", async ({ page, isMobile }) => {
  await page.goto("/products");
  const columns = () =>
    page.evaluate(() => {
      const boxes = [...document.querySelectorAll("main article")].map((card) =>
        Math.round(card.getBoundingClientRect().top),
      );
      return boxes.filter((top) => top === boxes[0]).length;
    });

  // The list streams in after the shell: poll instead of measuring at once.
  if (isMobile) {
    await expect.poll(columns).toBe(2);
    await expect(button(page, "4 cột")).toBeHidden();
    return;
  }
  await expect.poll(columns).toBe(6);
  await button(page, "4 cột").click();
  await expect.poll(columns).toBe(4);
  await page.reload();
  await expect.poll(columns).toBe(4);
  await expectClean(page);
});

test("a product shows colours, sizes, stock and its size chart", async ({ page }) => {
  await page.goto("/products?category=dam-vay-lien");
  // The card already shows the colours (e2e/product-card.spec.ts has the rest).
  await expect(
    page.getByRole("group", { name: "Màu của Linh Lan Dress" }).getByRole("button"),
  ).toHaveCount(3);

  await card(page, "Linh Lan Dress").click();

  await expect(heading(page, "Linh Lan Dress")).toBeVisible();
  // The trade name in both languages, the Vietnamese name as a second line (B4).
  await expect(page.getByRole("main").getByText("Đầm Ngắn Linh Lan", { exact: true })).toBeVisible();
  await expect(page).toHaveTitle("Linh Lan Dress · Mirra");
  await photosLoaded(page);
  const sizes = page.getByRole("group", { name: vi.product.size, exact: true });
  const radio = (name: string) => sizes.getByRole("radio", { name, exact: true });
  await expect(radio("L, hết hàng")).toBeDisabled();

  await sizes.getByText("S", { exact: true }).click();
  await expect(page.getByText("Chỉ còn 2 sản phẩm size S màu Kem")).toBeVisible();
  // Radio buttons: the arrows move the choice and skip what is sold out.
  await radio("S").press("ArrowRight");
  await expect(radio("M")).toBeChecked();
  await radio("M").press("ArrowRight");
  await expect(radio("S")).toBeChecked();

  const photo = page.getByRole("img", { name: /^Linh Lan Dress, ảnh 1/ });
  await expect(photo).toHaveAttribute("src", /linh-lan-dress\/0-0/);
  await expect(photo).toHaveCSS("object-fit", "contain");
  // Inside the fieldset: the related cards below carry the same colour names.
  await page.locator("fieldset").getByTitle("Đen", { exact: true }).click();
  await expect(photo).toHaveAttribute("src", /linh-lan-dress\/1-0/);

  const guide = button(page, vi.sizeGuide.open);
  await guide.click();
  const popup = dialog(page, vi.sizeGuide.title);
  await expect(popup.getByRole("table")).toBeVisible();
  await expect(popup.getByRole("button", { name: vi.drawer.close, exact: true })).toBeFocused();
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  await page.keyboard.press("Escape");
  await expect(popup).toBeHidden();
  await expect(guide).toBeFocused();

  await expect(page.getByRole("heading", { name: vi.product.related })).toBeVisible();
  await expect(cards(page)).toHaveCount(6);
  await expectClean(page);
});

test("search previews, goes to the results and remembers the words", async ({ page }) => {
  await page.goto("/");
  await button(page, vi.search.open).click();
  const overlay = dialog(page, vi.search.title);
  const field = overlay.getByRole("searchbox", { name: vi.search.field });
  await expect(field).toBeFocused();

  await field.fill("lụa dài");

  await expect(overlay.getByText('1 kết quả cho "lụa dài"')).toBeVisible();
  await expect(overlay.getByRole("link", { name: "May Silk Dress" })).toBeVisible();
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  await field.press("Enter");

  await expect(overlay).toBeHidden();
  await expect(heading(page, 'Kết quả cho "lụa dài"')).toBeVisible();
  await expect(cards(page)).toHaveCount(1);

  await button(page, vi.search.open).click();
  await expect(field).toHaveValue("lụa dài");
  await expect(
    overlay.getByRole("region", { name: vi.search.recent }).getByRole("button", {
      name: "lụa dài",
    }),
  ).toBeVisible();
  await overlay.getByRole("button", { name: vi.search.close }).click();
  await expectClean(page);
});

test("an empty list offers a way on", async ({ page }) => {
  await page.goto("/products?category=quan&size=XL");

  await expect(page.getByRole("heading", { name: vi.list.empty.title })).toBeVisible();
  await button(page, vi.list.empty.clear).click();

  await expect(cards(page)).toHaveCount(1);
  expect(query(page)).toEqual({ category: "quan" });

  await page.goto("/products?q=khong-co-gi");
  await expect(page.getByRole("heading", { name: vi.list.empty.title })).toBeVisible();
  await page.getByRole("link", { name: vi.list.empty.viewAll }).click();
  await expect(heading(page, vi.list.all)).toBeVisible();
  await expectClean(page);
});

test("a failing core shows why, with a way to try again", async ({ page, request }) => {
  const asked = async () =>
    ((await (await request.get(`${STUB}/__requests`)).json()) as { path: string }[]).filter(
      ({ path }) => path.includes(BROKEN_SEARCH),
    ).length;

  await page.goto(`/products?q=${BROKEN_SEARCH}`);

  await expect(heading(page, vi.catalog.errorTitle)).toBeVisible();
  await expect(page.getByRole("main").getByRole("alert")).toHaveText(vi.errors.INTERNAL_ERROR);
  const before = await asked();
  await button(page, vi.catalog.retry).click();
  await expect.poll(asked).toBeGreaterThan(before);
  await expect(heading(page, vi.catalog.errorTitle)).toBeVisible();
});

test("an unknown product answers 404", async ({ page }) => {
  const response = await page.goto("/products/khong-co");

  expect(response?.status()).toBe(404);
  await expect(heading(page, vi.notFound.title)).toBeVisible();
});

test("the server reads the catalog for the visitor, without a session", async ({
  page,
  request,
}, info) => {
  const visitor = info.project.name === "mobile" ? "198.51.100.20" : "198.51.100.10";
  await page.setExtraHTTPHeaders({ "x-forwarded-for": visitor });

  await page.goto("/products?category=dam-vay-lien", { waitUntil: "networkidle" });

  const requests = (await (await request.get(`${STUB}/__requests`)).json()) as {
    path: string;
    forwardedFor: string | null;
    authorization: string | null;
  }[];
  const theirs = requests.filter(({ forwardedFor }) => forwardedFor === visitor);
  expect(theirs.map(({ path }) => path)).toContain(
    "/products?category=dam-vay-lien&page=1&page_size=24",
  );
  // The cards on the screen are not fetched ahead: that would spend the visitor's rate limit.
  expect(theirs.filter(({ path }) => path.startsWith("/products/"))).toEqual([]);
  expect(requests.every(({ authorization }) => authorization === null)).toBe(true);
});
