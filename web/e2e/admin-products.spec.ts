// WPRD-E1..E7: products, prices and the FAQ screen in the browser (A03, A04, A07; plan C8
// section 5) with core-api mocked by e2e/core-mock.ts (`mockCatalogAdmin`, the shapes of plan C8
// section 2) and ai-service by e2e/ai-mock.ts. Desktop only (B8): the mobile project skips these.
import { deflateSync } from "node:zlib";

import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { ADMIN_USER, STAFF_USER } from "../src/test/admin-data.mjs";
import { DRAFT, PRODUCT_ID } from "../src/test/products-data.mjs";
import { mockAi } from "./ai-mock";
import { collectErrors, formField, mockCatalogAdmin, mockCore, sidewaysOverflow } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const MEDIA = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}/media`;
const t = vi.admin.products;
const f = vi.admin.faqs;
const EDITOR = `/admin/products/${PRODUCT_ID}`;

const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});
function crc32(data: Buffer): number {
  let c = 0xffffffff;
  for (const byte of data) c = CRC_TABLE[(c ^ byte) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

/** A plain cream RGB PNG of `width`×`height`, decodable by the browser (the 4:5 check reads it). */
function png(width: number, height: number): Buffer {
  const chunk = (type: string, data: Buffer) => {
    const length = Buffer.alloc(4);
    length.writeUInt32BE(data.length);
    const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(crc32(body));
    return Buffer.concat([length, body, crc]);
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header.set([8, 2, 0, 0, 0], 8); // 8 bits, RGB
  const row = Buffer.concat([Buffer.from([0]), Buffer.alloc(width * 3, 0xee)]); // filter 0
  const pixels = Buffer.concat(Array.from({ length: height }, () => row));
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", header),
    chunk("IDAT", deflateSync(pixels)),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}
const photo = (name: string, width: number, height: number) => ({ name, mimeType: "image/png", buffer: png(width, height) });

/** A signed-in staff member (or Admin) whose core answers the C8 routes. */
async function staff(page: Page, user = STAFF_USER) {
  const core = await mockCore(page, true);
  core.user = { ...user };
  const catalog = mockCatalogAdmin(core, MEDIA);
  return { core, catalog };
}

const kem = (id: string, size: string) => ({
  id,
  sku: `MR031-C1-${size}`,
  color: "Kem",
  color_hex: "#f3e9d2",
  size,
  weight_gram: 350,
  stock: 4,
  has_history: false,
});
const region = (page: Page, name: string) => page.getByRole("region", { name, exact: true });
const dialog = (page: Page) => page.getByRole("dialog");

test.beforeEach(({ isMobile }) => {
  test.skip(isMobile, "The back office is desktop only (B8)");
});

test("WPRD-E1: Staff filter the product list by category, price and status in the address", async ({ page }) => {
  const { core, catalog } = await staff(page);
  catalog.save({});
  const errors = collectErrors(page);

  await page.goto("/admin/products");
  const nav = page.getByRole("navigation", { name: vi.admin.nav });
  await expect(nav.getByRole("link", { name: vi.admin.productsNav })).toHaveAttribute("aria-current", "page");
  const table = page.getByRole("table", { name: t.table });
  await expect(table.getByText("Linen Shirt Dress")).toBeVisible();
  await expect(table.getByText(t.noPrice)).toBeVisible();
  expect(await sidewaysOverflow(page)).toBe(0);

  await page.getByRole("combobox", { name: t.category }).selectOption("ao-khoac");
  await expect(page).toHaveURL("/admin/products?category=ao-khoac");
  await expect(page.getByText(t.empty)).toBeVisible();
  const lists = core.calls.filter((call) => call.route === "GET /admin/products");
  expect(lists.at(-1)?.query).toBe("?category=ao-khoac&page=1&page_size=20");

  await page.getByRole("combobox", { name: t.category }).selectOption("");
  await page.getByRole("checkbox", { name: t.unpricedOnly }).check();
  await expect(page).toHaveURL("/admin/products?priced=false");
  await expect(table.getByText("Linen Shirt Dress")).toBeVisible();

  await page.getByRole("navigation", { name: t.statusTabs }).getByRole("link", { name: t.status.PUBLISHED }).click();
  await expect(page).toHaveURL("/admin/products?status=PUBLISHED&priced=false");
  await expect(page.getByText(t.empty)).toBeVisible();
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("WPRD-E2: Staff create a product from the AI draft and reuse its 4:5 photo", async ({ page }) => {
  const { core, catalog } = await staff(page);
  const ai = await mockAi(page);
  ai.routes["POST /product-drafts"] = () => ({ status: 200, body: DRAFT });
  const errors = collectErrors(page);

  await page.goto("/admin/products/new");
  await page.getByLabel(t.draft.photos).setInputFiles([photo("front.png", 720, 900), photo("tall.png", 720, 960)]);
  await expect(page.getByRole("list", { name: t.draft.picked }).getByRole("img")).toHaveCount(2);
  await page.getByRole("textbox", { name: t.draft.note }).fill("chất linen");
  await page.getByRole("button", { name: t.draft.submit }).click();

  await expect(page.getByText(t.draft.done)).toBeVisible();
  const sent = ai.calls.find((call) => call.route === "POST /product-drafts")!.body as string;
  expect(sent.match(/name="images"/g)).toHaveLength(2);
  expect(sent).toContain("chất linen");
  await expect(page.getByRole("textbox", { name: t.info.name })).toHaveValue(DRAFT.name);
  await expect(page.getByRole("textbox", { name: t.info.nameVi })).toHaveValue(DRAFT.name_vi);
  await expect(page.getByRole("combobox", { name: t.info.category })).toHaveValue("dam-vay-lien");
  // The four fields the AI wrote (the note above the form says it too, in a longer sentence).
  await expect(page.getByText(t.info.aiMark, { exact: true })).toHaveCount(4);

  await page.getByRole("checkbox", { name: t.draft.reuse }).check();
  await expect(page.getByText("1 ảnh không đúng 4:5 hoặc quá nhỏ nên sẽ không được dùng.")).toBeVisible();
  await page.getByRole("button", { name: t.info.create }).click();

  await expect(page).toHaveURL(`${EDITOR}?created=1`);
  await expect(page.getByRole("heading", { name: DRAFT.name, level: 1 })).toBeVisible();
  await expect(page.getByText(t.info.created)).toBeVisible();
  expect(core.calls.find((call) => call.route === "POST /admin/products")?.body).toMatchObject({ ai_generated: true });
  expect(core.count(`POST ${EDITOR}/images`)).toBe(1);
  await expect(region(page, t.images.groupAll).getByRole("img", { name: "Ảnh 1 – Mọi màu" })).toBeVisible();
  // The colours the AI saw are offered when adding variants.
  await expect(page.getByRole("button", { name: "Dùng màu Kem" })).toBeVisible();
  expect(catalog.state.product?.status).toBe("HIDDEN");
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("WPRD-E3: Staff add a colour in two sizes; stock links to A05 and A06", async ({ page }) => {
  const { core, catalog } = await staff(page);
  catalog.save({});

  await page.goto(EDITOR);
  const variants = region(page, t.variants.title);
  await expect(variants.getByRole("textbox", { name: t.variants.weight })).toHaveValue("350");
  await variants.getByRole("combobox", { name: t.variants.color }).fill("Kem");
  await variants.getByLabel(t.variants.hex).fill("#f3e9d2");
  await variants.getByRole("checkbox", { name: "S", exact: true }).check();
  await variants.getByRole("checkbox", { name: "M", exact: true }).check();
  await variants.getByRole("textbox", { name: t.variants.stock }).fill("5");
  await variants.getByRole("button", { name: "Thêm 2 biến thể" }).click();

  await expect(variants.getByText("Đã thêm 2 biến thể.")).toBeVisible();
  const table = page.getByRole("table", { name: t.variants.table });
  await expect(table.getByRole("row")).toHaveCount(3);
  await expect(table.getByRole("link", { name: "Tồn kho của MR031-C1-S" })).toHaveAttribute(
    "href",
    "/admin/inventory?q=MR031-C1-S",
  );
  expect(core.calls.filter((call) => call.route === `POST ${EDITOR}/variants`).map((call) => call.body)).toEqual([
    { color: "Kem", color_hex: "#f3e9d2", size: "S", weight_gram: 350, stock: 5 },
    { color: "Kem", color_hex: "#f3e9d2", size: "M", weight_gram: 350, stock: 5 },
  ]);
  // Stock was received: those variants have history and cannot be deleted.
  await expect(table.getByRole("button", { name: "Xóa biến thể MR031-C1-S" })).toBeDisabled();
});

test("WPRD-E4: a photo is checked for 4:5 in the browser, then uploaded to its colour", async ({ page }) => {
  const { core, catalog } = await staff(page);
  catalog.save({ variants: [kem("v-s", "S")] });

  await page.goto(EDITOR);
  const group = region(page, "Ảnh màu Kem");
  await expect(group.getByText(/Màu Kem chưa có ảnh tham chiếu thử đồ/)).toBeVisible();
  const input = group.getByLabel("Chọn ảnh cho Kem");
  await input.setInputFiles(photo("tall.png", 720, 960));
  await expect(group.getByText(t.images.problems.ratio)).toBeVisible();
  await expect(group.getByRole("button", { name: "Tải ảnh lên cho Kem" })).toHaveCount(0);

  await input.setInputFiles(photo("flat.png", 720, 900));
  await expect(group.getByText("720×900 px")).toBeVisible();
  await group.getByRole("combobox", { name: t.images.kind, exact: true }).selectOption("FLAT_LAY");
  await group.getByRole("button", { name: "Tải ảnh lên cho Kem" }).click();

  await expect(page.getByText(t.images.uploaded)).toBeVisible();
  await expect(group.getByText(t.images.reference)).toBeVisible();
  await expect(group.getByText(/chưa có ảnh tham chiếu/)).toHaveCount(0);
  const upload = core.calls.find((call) => call.route === `POST ${EDITOR}/images`)!;
  expect(formField(upload.raw, "kind")).toBe("FLAT_LAY");
  expect(formField(upload.raw, "color")).toBe("Kem");
});

test("WPRD-E5: try-on is refused while a colour has no reference photo", async ({ page }) => {
  const { catalog } = await staff(page);
  catalog.save({
    variants: [kem("v-s", "S"), { ...kem("v-d", "S"), sku: "MR031-C2-S", color: "Đen", color_hex: "#111111" }],
    images: [{ id: "i-1", url: `${MEDIA}/products/linh-lan-1.webp`, color: "Kem", kind: "FLAT_LAY", position: 0, is_tryon_reference: true }],
  });
  const errors = collectErrors(page, [`/admin/products/${PRODUCT_ID}/try-on`]);

  await page.goto(EDITOR);
  const tryOn = region(page, t.tryOn.title);
  await expect(tryOn.getByText("Các màu chưa có ảnh tham chiếu: Đen.")).toBeVisible();
  const toggle = tryOn.getByRole("switch", { name: t.tryOn.label });
  await toggle.click();
  await expect(tryOn.getByText(`${vi.errors.FLAT_LAY_REQUIRED} Các màu chưa có ảnh tham chiếu: Đen.`)).toBeVisible();
  await expect(toggle).toHaveAttribute("aria-checked", "false");
  expect(errors).toEqual([]);
});

test("WPRD-E6: an Admin prices and publishes, and a clashing promotion is marked", async ({ page }) => {
  const { core, catalog } = await staff(page, ADMIN_USER);
  catalog.save({
    variants: [kem("v-s", "S")],
    images: [{ id: "i-1", url: `${MEDIA}/products/linh-lan-1.webp`, color: null, kind: "MODEL", position: 0, is_tryon_reference: true }],
  });
  catalog.state.promotions = [
    {
      id: "960e0000-0000-4000-8000-000000000001",
      product_id: PRODUCT_ID,
      sale_price: 590_000,
      starts_at: "2026-01-01T00:00:00Z",
      ends_at: "2030-01-01T00:00:00Z",
      state: "ACTIVE",
    },
  ];
  const errors = collectErrors(page, [`/admin/products/${PRODUCT_ID}/promotions`]);

  await page.goto(EDITOR);
  const pricing = region(page, t.pricing.title);
  await pricing.getByRole("textbox", { name: t.pricing.price }).fill("690.000");
  await pricing.getByRole("checkbox", { name: t.pricing.publish }).check();
  await pricing.getByRole("button", { name: t.pricing.save }).click();
  await expect(pricing.getByText(t.pricing.savedPublished)).toBeVisible();
  await expect(pricing.getByText(t.pricing.published)).toBeVisible();
  expect(core.calls.find((call) => call.route === `PUT ${EDITOR}/price`)?.body).toEqual({ price: 690_000, publish: true });

  const promotions = region(page, t.promotions.title);
  await promotions.getByRole("button", { name: t.promotions.add }).click();
  await dialog(page).getByLabel(t.promotions.salePrice).fill("550000");
  await dialog(page).getByLabel(t.promotions.starts).fill("2029-12-01T09:00");
  await dialog(page).getByLabel(t.promotions.ends).fill("2029-12-10T21:00");
  await dialog(page).getByRole("button", { name: t.promotions.save }).click();
  await expect(dialog(page).getByText(t.promotions.overlapText)).toBeVisible();
  // The open dialog hides the page behind it from assistive technology (aria-hidden), so the
  // marked row is looked up past that; it stays in sight behind the overlay.
  const hidden = { includeHidden: true } as const;
  const behind = page
    .getByRole("region", { name: t.promotions.title, exact: true, ...hidden })
    .getByRole("table", { name: t.promotions.table, ...hidden });
  await expect(behind.getByRole("row", hidden).nth(1)).toHaveAttribute("aria-invalid", "true");
  await expect(behind.getByText(t.promotions.overlap)).toBeVisible();
  expect(core.calls.find((call) => call.route === `POST ${EDITOR}/promotions`)?.body).toEqual({
    sale_price: 550_000,
    starts_at: "2029-12-01T02:00:00.000Z",
    ends_at: "2029-12-10T14:00:00.000Z",
  });

  await dialog(page).getByLabel(t.promotions.starts).fill("2030-02-01T00:00");
  await dialog(page).getByLabel(t.promotions.ends).fill("2030-02-10T00:00");
  await dialog(page).getByRole("button", { name: t.promotions.save }).click();
  await expect(promotions.getByText(t.promotions.saved)).toBeVisible();
  const table = promotions.getByRole("table", { name: t.promotions.table });
  await expect(table.getByText(t.promotions.states.SCHEDULED)).toBeVisible();
  await expect(table.getByText(t.promotions.overlap)).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("WPRD-E7: Staff hide an FAQ, read the policies and write a new entry", async ({ page }) => {
  const { core } = await staff(page);

  await page.goto("/admin/faqs");
  const table = page.getByRole("table", { name: f.table });
  await expect(table.getByText("Bao lâu thì nhận được hàng?")).toBeVisible();
  await table.getByRole("switch", { name: "Hiển thị “Bao lâu thì nhận được hàng?”" }).click();
  await expect(page.getByText("Đã ẩn “Bao lâu thì nhận được hàng?”.")).toBeVisible();
  expect(core.calls.find((call) => call.route.startsWith("PATCH /admin/faqs/"))?.body).toEqual({ active: false });

  await page.getByRole("navigation", { name: f.tabs }).getByRole("link", { name: f.kinds.POLICY }).click();
  await expect(page).toHaveURL("/admin/faqs?kind=POLICY");
  await expect(table.getByText("Đổi trả trong bao lâu?")).toBeVisible();

  await page.getByRole("button", { name: f.add }).click();
  await expect(dialog(page).getByRole("combobox", { name: f.kind })).toHaveValue("POLICY");
  await dialog(page).getByRole("textbox", { name: f.question }).fill("Phí đổi size");
  await dialog(page).getByRole("textbox", { name: f.answer }).fill("Miễn phí đổi size một lần trong 7 ngày.");
  await dialog(page).getByRole("button", { name: f.save }).click();
  await expect(page.getByText("Đã lưu “Phí đổi size”.")).toBeVisible();
  await expect(table.getByRole("cell", { name: "Phí đổi size", exact: true })).toBeVisible();
  expect(core.calls.find((call) => call.route === "POST /admin/faqs")?.body).toEqual({
    question: "Phí đổi size",
    answer: "Miễn phí đổi size một lần trong 7 ngày.",
    kind: "POLICY",
    active: true,
  });
});
