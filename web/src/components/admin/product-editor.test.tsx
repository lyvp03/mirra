// WPRD-03..04: the editor A04 of an existing product: variants, photos and the try-on switch
// with their refusals; the price and visibility of Staff and Admin, and the Admin's promotions
// with an overlap (plan C8 sections 2, 4 and 5), against a fake core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeCore, json, problem, signedInRoutes, type Call } from "@/test/core";
import { ADMIN, STAFF } from "@/test/admin";
import { CATEGORIES } from "@/test/catalog";
import {
  adminImage,
  BAGS,
  ENDED_PROMOTION,
  IMAGE_1,
  IMAGE_2,
  newProduct,
  PRODUCT_ID,
  promotion,
  PROMOTION_ACTIVE,
  SIZE_CHARTS,
  stockedProduct,
  VARIANT_M,
  VARIANT_S,
} from "@/test/products";
import { renderApp } from "@/test/render";
import type { User } from "@/lib/auth/schemas";
import type { AdminProduct } from "@/lib/admin/catalog-schemas";

import vi_ from "../../../messages/vi.json";
import { ProductEditorScreen } from "./product-editor";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/products/x",
  useRouter: () => navigation,
}));

const pixels = vi.hoisted(() => new Map<string, { width: number; height: number }>());
vi.mock("@/lib/admin/image-file", () => ({
  readImageSize: async (file: File) => pixels.get(file.name) ?? null,
  previewUrl: (file: File) => `blob:${file.name}`,
  revokePreview: () => undefined,
}));

const t = vi_.admin.products;
const errors = vi_.errors;
const PRODUCT = `GET /admin/products/${PRODUCT_ID}`;
const VARIANTS = `POST /admin/products/${PRODUCT_ID}/variants`;
const UPLOAD = `POST /admin/products/${PRODUCT_ID}/images`;
const TRY_ON = `PUT /admin/products/${PRODUCT_ID}/try-on`;
const PRICE = `PUT /admin/products/${PRODUCT_ID}/price`;
const PATCH = `PATCH /admin/products/${PRODUCT_ID}`;
const PROMOTIONS = `GET /admin/products/${PRODUCT_ID}/promotions`;
const NEW_PROMOTION = `POST /admin/products/${PRODUCT_ID}/promotions`;

type Routes = Parameters<typeof fakeCore>[0];

/** A core that answers `product` (changed by the routes the test adds) to `user`. */
function editor(product: AdminProduct, routes: Routes = {}, user: User = STAFF) {
  const core = fakeCore({
    ...signedInRoutes(user),
    "GET /categories": () => json(200, { items: CATEGORIES }),
    "GET /admin/size-charts": () => json(200, { items: SIZE_CHARTS }),
    [PRODUCT]: () => json(200, product),
    ...routes,
  });
  renderApp(<ProductEditorScreen id={PRODUCT_ID} />, core);
  return core;
}

const bodies = (core: ReturnType<typeof fakeCore>, route: string) =>
  core.calls.filter((call: Call) => call.route === route).map((call) => call.body);
const section = async (name: string) => within(await screen.findByRole("region", { name }));
const dialog = () => within(screen.getByRole("dialog"));
const png = (name: string) => new File([new Uint8Array(2000)], name, { type: "image/png" });

afterEach(() => {
  navigation.push.mockReset();
  pixels.clear();
});

describe("variants, photos and try-on (WPRD-03)", () => {
  it("lists the variants with stock read-only, links to A05/A06, and no delete once sold", async () => {
    editor(stockedProduct());

    const table = within(await screen.findByRole("table", { name: t.variants.table }));
    const [small, medium] = table.getAllByRole("row").slice(1);
    expect(within(small).getByText("MR031-C1-S")).toBeInTheDocument();
    expect(within(small).getByText("350 g")).toBeInTheDocument();
    expect(within(small).getByText("4")).toBeInTheDocument();
    expect(within(small).getByRole("link", { name: "Tồn kho của MR031-C1-S" })).toHaveAttribute(
      "href",
      "/admin/inventory?q=MR031-C1-S",
    );
    expect(within(small).getByRole("link", { name: "Sổ kho của MR031-C1-S" })).toHaveAttribute(
      "href",
      `/admin/inventory/ledger?variant_id=${VARIANT_S}`,
    );
    const locked = within(small).getByRole("button", { name: "Xóa biến thể MR031-C1-S" });
    expect(locked).toBeDisabled();
    expect(locked).toHaveAccessibleDescription(t.variants.hasHistory);
    expect(within(medium).getByRole("button", { name: "Xóa biến thể MR031-C1-M" })).toBeEnabled();
    // No stock field anywhere: it changes on A05 only.
    expect(screen.queryByRole("textbox", { name: vi_.admin.inventoryList.delta })).not.toBeInTheDocument();
    // The product has orders: hide it rather than delete it.
    expect(screen.getByRole("button", { name: t.info.delete })).toBeDisabled();
  });

  it("adds a new colour in two sizes with the category's weight and a generated SKU", async () => {
    let product = stockedProduct();
    const core = editor(product, {
      [PRODUCT]: () => json(200, product),
      [VARIANTS]: (call) => {
        const sent = call.body as { size: string };
        product = { ...product, variants: [...product.variants, { ...product.variants[1], id: `v-${sent.size}`, sku: `MR031-C2-${sent.size}`, color: "Xanh rêu", size: sent.size }] };
        return json(201, product.variants.at(-1));
      },
    });
    const variants = await section(t.variants.title);
    await screen.findByRole("table", { name: t.variants.table });

    expect(variants.getByRole("textbox", { name: t.variants.weight })).toHaveValue("350");
    expect(variants.getByText("Mặc định theo danh mục: 350 g.")).toBeInTheDocument();
    fireEvent.change(variants.getByRole("combobox", { name: t.variants.color }), { target: { value: "Xanh rêu" } });
    fireEvent.change(variants.getByLabelText(t.variants.hex), { target: { value: "#4b5d3a" } });
    fireEvent.click(variants.getByRole("checkbox", { name: "S" }));
    fireEvent.click(variants.getByRole("checkbox", { name: "M" }));
    fireEvent.change(variants.getByRole("textbox", { name: t.variants.stock }), { target: { value: "3" } });
    fireEvent.click(variants.getByRole("button", { name: "Thêm 2 biến thể" }));

    expect(await screen.findByText("Đã thêm 2 biến thể.")).toBeInTheDocument();
    expect(bodies(core, VARIANTS)).toEqual([
      { color: "Xanh rêu", color_hex: "#4b5d3a", size: "S", weight_gram: 350, stock: 3 },
      { color: "Xanh rêu", color_hex: "#4b5d3a", size: "M", weight_gram: 350, stock: 3 },
    ]);
    await waitFor(() => expect(screen.getByText("MR031-C2-M")).toBeInTheDocument());
  });

  it("keeps an existing colour's code, skips its sizes, and shows SKU_TAKEN by its field", async () => {
    const core = editor(stockedProduct(), { [VARIANTS]: () => problem(409, "SKU_TAKEN") });
    const variants = await section(t.variants.title);
    await screen.findByRole("table", { name: t.variants.table });

    fireEvent.change(variants.getByRole("combobox", { name: t.variants.color }), { target: { value: "kem" } });
    expect(variants.getByText("Màu đã có: dùng lại mã màu #f3e9d2.")).toBeInTheDocument();
    expect(variants.getByRole("checkbox", { name: "S" })).toBeDisabled();
    fireEvent.click(variants.getByRole("checkbox", { name: "L" }));
    fireEvent.click(variants.getByRole("checkbox", { name: "XL" }));
    fireEvent.change(variants.getByRole("textbox", { name: t.variants.sku }), { target: { value: "mr-kem-l" } });
    fireEvent.click(variants.getByRole("button", { name: "Thêm 2 biến thể" }));
    expect(variants.getByText(t.validation.skuOneSize)).toBeInTheDocument();
    expect(core.count(VARIANTS)).toBe(0);

    fireEvent.click(variants.getByRole("checkbox", { name: "XL" }));
    fireEvent.click(variants.getByRole("button", { name: "Thêm 1 biến thể" }));
    expect(await variants.findByText(t.validation.skuTaken)).toBeInTheDocument();
    expect(bodies(core, VARIANTS)).toEqual([{ color: "kem", size: "L", sku: "MR-KEM-L", weight_gram: 350, stock: 0 }]);
  });

  it("edits a sold variant's SKU and weight only, and deletes an unsold one", async () => {
    let product = stockedProduct();
    const core = editor(product, {
      [PRODUCT]: () => json(200, product),
      [`PATCH /admin/variants/${VARIANT_S}`]: () => json(200, { ...product.variants[0], sku: "MR031-KEM-S" }),
      [`DELETE /admin/variants/${VARIANT_M}`]: () => {
        product = { ...product, variants: product.variants.slice(0, 1) };
        return json(204);
      },
    });
    await screen.findByRole("table", { name: t.variants.table });

    fireEvent.click(screen.getByRole("button", { name: "Sửa biến thể MR031-C1-S" }));
    expect(dialog().getByText(t.variants.historyLocked)).toBeInTheDocument();
    expect(dialog().getByRole("textbox", { name: t.variants.color })).toHaveAttribute("readonly");
    fireEvent.change(dialog().getByRole("textbox", { name: t.variants.columns.sku }), { target: { value: "mr031-kem-s" } });
    fireEvent.change(dialog().getByRole("textbox", { name: t.variants.weight }), { target: { value: "380" } });
    fireEvent.click(dialog().getByRole("button", { name: t.variants.save }));
    expect(await screen.findByText("Đã lưu biến thể MR031-KEM-S.")).toBeInTheDocument();
    expect(bodies(core, `PATCH /admin/variants/${VARIANT_S}`)).toEqual([{ sku: "MR031-KEM-S", weight_gram: 380 }]);

    fireEvent.click(screen.getByRole("button", { name: "Xóa biến thể MR031-C1-M" }));
    fireEvent.click(dialog().getByRole("button", { name: t.variants.deleteConfirm }));
    expect(await screen.findByText("Đã xóa biến thể MR031-C1-M.")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("MR031-C1-M")).not.toBeInTheDocument());
  });

  it("checks a photo before sending it, then uploads it to its colour as multipart", async () => {
    let product = stockedProduct();
    const core = editor(product, {
      [PRODUCT]: () => json(200, product),
      [UPLOAD]: () => {
        const image = adminImage({ id: IMAGE_2, kind: "FLAT_LAY", position: 1, url: "http://media.test/b.webp" });
        product = { ...product, images: [...product.images, image] };
        return json(201, image);
      },
    });
    const photos = await section(t.images.title);
    const kem = within(await photos.findByRole("region", { name: "Ảnh màu Kem" }));
    expect(kem.getByText(t.images.reference)).toBeInTheDocument();
    expect(kem.getByRole("img", { name: "Ảnh 1 – Kem" })).toBeInTheDocument();

    pixels.set("tall.png", { width: 720, height: 960 });
    fireEvent.change(kem.getByLabelText("Chọn ảnh cho Kem"), { target: { files: [png("tall.png")] } });
    expect(await kem.findByText(t.images.problems.ratio)).toBeInTheDocument();
    expect(kem.queryByRole("button", { name: "Tải ảnh lên cho Kem" })).not.toBeInTheDocument();

    pixels.set("small.png", { width: 400, height: 500 });
    fireEvent.change(kem.getByLabelText("Chọn ảnh cho Kem"), { target: { files: [png("small.png")] } });
    expect(await kem.findByText(t.images.problems.small)).toBeInTheDocument();

    pixels.set("flat.png", { width: 720, height: 900 });
    fireEvent.change(kem.getByLabelText("Chọn ảnh cho Kem"), { target: { files: [png("flat.png")] } });
    expect(await kem.findByText("720×900 px")).toBeInTheDocument();
    expect(kem.getByRole("img", { name: t.images.preview })).toHaveAttribute("src", "blob:flat.png");
    fireEvent.change(kem.getByRole("combobox", { name: t.images.kind }), { target: { value: "FLAT_LAY" } });
    fireEvent.click(kem.getByRole("button", { name: "Tải ảnh lên cho Kem" }));

    expect(await photos.findByText(t.images.uploaded)).toBeInTheDocument();
    const sent = core.calls.find((call) => call.route === UPLOAD)!.init.body as FormData;
    expect((sent.get("file") as File).name).toBe("flat.png");
    expect(sent.get("kind")).toBe("FLAT_LAY");
    expect(sent.get("color")).toBe("Kem");
    expect(await kem.findByRole("img", { name: "Ảnh 2 – Kem" })).toBeInTheDocument();
  });

  it("reorders a photo, flags a colour without a reference, and explains FLAT_LAY_REQUIRED", async () => {
    const product = stockedProduct({
      try_on_enabled: true,
      images: [adminImage(), adminImage({ id: IMAGE_2, position: 1, is_tryon_reference: false })],
      colours: [
        { color: "Kem", color_hex: "#f3e9d2", has_reference: true },
        { color: "Xanh rêu", color_hex: "#4b5d3a", has_reference: false },
      ],
    });
    const core = editor(product, {
      [`PATCH /admin/images/${IMAGE_2}`]: () => json(200, { items: product.images }),
      [`DELETE /admin/images/${IMAGE_1}`]: () =>
        problem(409, "FLAT_LAY_REQUIRED", { reason: "MISSING_REFERENCE", colors: ["Kem"] }),
    });
    const photos = await section(t.images.title);
    await photos.findByRole("region", { name: "Ảnh màu Kem" });

    expect(photos.getByText(/Màu Xanh rêu chưa có ảnh tham chiếu thử đồ/)).toBeInTheDocument();
    expect(photos.getByRole("button", { name: "Đưa ảnh 1 – Kem lên trước" })).toBeDisabled();
    fireEvent.click(photos.getByRole("button", { name: "Đưa ảnh 2 – Kem lên trước" }));
    await waitFor(() => expect(bodies(core, `PATCH /admin/images/${IMAGE_2}`)).toEqual([{ position: 0 }]));

    fireEvent.change(photos.getByRole("combobox", { name: "Loại ảnh 2 – Kem" }), { target: { value: "FLAT_LAY" } });
    await waitFor(() => expect(bodies(core, `PATCH /admin/images/${IMAGE_2}`)).toHaveLength(2));
    expect(bodies(core, `PATCH /admin/images/${IMAGE_2}`)[1]).toEqual({ kind: "FLAT_LAY" });

    fireEvent.click(photos.getByRole("button", { name: "Xóa ảnh 1 – Kem" }));
    fireEvent.click(dialog().getByRole("button", { name: t.images.deleteConfirm }));
    expect(
      await dialog().findByText(`${errors.FLAT_LAY_REQUIRED} Các màu chưa có ảnh tham chiếu: Kem.`),
    ).toBeInTheDocument();
  });

  it("turns try-on on; FLAT_LAY_REQUIRED names the colours", async () => {
    let answer = problem(409, "FLAT_LAY_REQUIRED", { reason: "MISSING_REFERENCE", colors: ["Xanh rêu"] });
    const core = editor(stockedProduct(), { [TRY_ON]: () => answer });
    const tryOn = await section(t.tryOn.title);
    const toggle = await tryOn.findByRole("switch", { name: t.tryOn.label });
    expect(toggle).toHaveAttribute("aria-checked", "false");

    fireEvent.click(toggle);
    expect(
      await tryOn.findByText(`${errors.FLAT_LAY_REQUIRED} Các màu chưa có ảnh tham chiếu: Xanh rêu.`),
    ).toBeInTheDocument();
    expect(bodies(core, TRY_ON)).toEqual([{ enabled: true }]);

    answer = json(200, stockedProduct({ try_on_enabled: true }));
    fireEvent.click(toggle);
    expect(await tryOn.findByText(t.tryOn.enabled)).toBeInTheDocument();
    expect(tryOn.getByRole("switch", { name: t.tryOn.label })).toHaveAttribute("aria-checked", "true");
  });

  it("has no try-on for an accessory, and says why", async () => {
    const core = editor(newProduct({ category: BAGS }));
    const tryOn = await section(t.tryOn.title);
    const toggle = await tryOn.findByRole("switch", { name: t.tryOn.label });

    expect(toggle).toBeDisabled();
    expect(toggle).toHaveAccessibleDescription("Danh mục Túi xách là phụ kiện nên không thử đồ được.");
    expect(core.count(TRY_ON)).toBe(0);
  });
});

describe("price, visibility and promotions (WPRD-04)", () => {
  it("shows Staff the price read-only, no promotions, and why a product cannot be shown", async () => {
    const core = editor(stockedProduct({ price: 690_000, publish_missing: ["IMAGE"] }), {
      [PATCH]: () => problem(409, "NOT_PUBLISHABLE", { missing: ["IMAGE"] }),
    });
    const pricing = await section(t.pricing.title);
    expect(await pricing.findByText("690.000đ")).toBeInTheDocument();
    expect(pricing.queryByRole("textbox", { name: t.pricing.price })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: t.promotions.title })).not.toBeInTheDocument();
    expect(pricing.getByText("Còn thiếu để công khai: ảnh.")).toBeInTheDocument();

    fireEvent.click(pricing.getByRole("button", { name: t.pricing.show }));
    await waitFor(() => expect(bodies(core, PATCH)).toEqual([{ status: "PUBLISHED" }]));
    expect(await pricing.findAllByText("Còn thiếu để công khai: ảnh.")).toHaveLength(2);
    expect(core.count(PROMOTIONS)).toBe(0);
    expect(core.count(PRICE)).toBe(0);
  });

  it("tells Staff an Admin sets the first price, and lets them hide a published product", async () => {
    const core = editor(newProduct(), {}, STAFF);
    const pricing = await section(t.pricing.title);
    expect(await pricing.findByText(t.pricing.noPrice)).toBeInTheDocument();
    expect(pricing.getByText(t.pricing.staffNoPrice)).toBeInTheDocument();
    expect(pricing.queryByRole("button", { name: t.pricing.show })).not.toBeInTheDocument();
    expect(core.count(PATCH)).toBe(0);
  });

  it("lets an Admin price and publish; NOT_PUBLISHABLE lists what is missing", async () => {
    let answer = problem(409, "NOT_PUBLISHABLE", { missing: ["VARIANT", "IMAGE"] });
    const core = editor(newProduct(), { [PRICE]: () => answer, [PROMOTIONS]: () => json(200, { items: [] }) }, ADMIN);
    const pricing = await section(t.pricing.title);
    const price = await pricing.findByRole("textbox", { name: t.pricing.price });

    fireEvent.change(price, { target: { value: "abc" } });
    fireEvent.click(pricing.getByRole("button", { name: t.pricing.save }));
    expect(pricing.getByText(t.validation.priceInvalid)).toBeInTheDocument();
    expect(core.count(PRICE)).toBe(0);

    fireEvent.change(price, { target: { value: "690.000" } });
    fireEvent.click(pricing.getByRole("checkbox", { name: t.pricing.publish }));
    fireEvent.click(pricing.getByRole("button", { name: t.pricing.save }));
    expect(await pricing.findByText("Còn thiếu để công khai: biến thể, ảnh.")).toBeInTheDocument();
    expect(bodies(core, PRICE)).toEqual([{ price: 690_000, publish: true }]);

    answer = json(200, stockedProduct({ price: 690_000, status: "PUBLISHED", publish_missing: [] }));
    fireEvent.click(pricing.getByRole("button", { name: t.pricing.save }));
    expect(await pricing.findByText(t.pricing.savedPublished)).toBeInTheDocument();
    expect(pricing.getByText(t.pricing.published)).toBeInTheDocument();
    expect(pricing.getByRole("button", { name: t.pricing.hide })).toBeInTheDocument();
    // The slug of a published product is locked (D8).
    expect(screen.getByRole("textbox", { name: t.info.slug })).toHaveAttribute("readonly");
  });

  it("lists an Admin's promotions, adds one in Vietnam time and marks the one it overlaps", async () => {
    let answer = problem(409, "PROMOTION_OVERLAP", { promotion_id: PROMOTION_ACTIVE });
    const core = editor(
      stockedProduct({ price: 690_000, sale_price: 590_000, status: "PUBLISHED" }),
      {
        [PROMOTIONS]: () => json(200, { items: [promotion(), ENDED_PROMOTION] }),
        [NEW_PROMOTION]: () => answer,
      },
      ADMIN,
    );
    const promotions = await section(t.promotions.title);
    const table = within(await promotions.findByRole("table", { name: t.promotions.table }));
    const [active, ended] = table.getAllByRole("row").slice(1);
    expect(within(active).getByText(t.promotions.states.ACTIVE)).toBeInTheDocument();
    expect(within(active).getByText("590.000đ")).toBeInTheDocument();
    expect(within(active).getByRole("button", { name: "Sửa khuyến mãi 590.000đ" })).toBeInTheDocument();
    expect(within(ended).getByText(t.promotions.states.ENDED)).toBeInTheDocument();
    expect(within(ended).getByText(t.promotions.readOnly)).toBeInTheDocument();
    expect(within(ended).queryByRole("button")).not.toBeInTheDocument();

    fireEvent.click(promotions.getByRole("button", { name: t.promotions.add }));
    expect(dialog().getByText("Giá bán 690.000đ. Giờ Việt Nam (UTC+7).")).toBeInTheDocument();
    fireEvent.change(dialog().getByLabelText(t.promotions.salePrice), { target: { value: "690000" } });
    fireEvent.change(dialog().getByLabelText(t.promotions.starts), { target: { value: "2026-12-09T09:00" } });
    fireEvent.change(dialog().getByLabelText(t.promotions.ends), { target: { value: "2026-12-08T09:00" } });
    fireEvent.click(dialog().getByRole("button", { name: t.promotions.save }));
    expect(dialog().getByText(t.validation.salePriceNotLower)).toBeInTheDocument();
    expect(dialog().getByText(t.validation.endBeforeStart)).toBeInTheDocument();
    expect(core.count(NEW_PROMOTION)).toBe(0);

    fireEvent.change(dialog().getByLabelText(t.promotions.salePrice), { target: { value: "550.000" } });
    fireEvent.change(dialog().getByLabelText(t.promotions.ends), { target: { value: "2026-12-20T23:59" } });
    fireEvent.click(dialog().getByRole("button", { name: t.promotions.save }));
    expect(await dialog().findByText(`${errors.PROMOTION_OVERLAP} ${t.promotions.overlapText}`)).toBeInTheDocument();
    expect(bodies(core, NEW_PROMOTION)).toEqual([
      { sale_price: 550_000, starts_at: "2026-12-09T02:00:00.000Z", ends_at: "2026-12-20T16:59:00.000Z" },
    ]);
    expect(active).toHaveAttribute("aria-invalid", "true");
    expect(within(active).getByText(t.promotions.overlap)).toBeInTheDocument();

    answer = json(201, promotion({ id: "p-new", sale_price: 550_000, state: "SCHEDULED" }));
    fireEvent.change(dialog().getByLabelText(t.promotions.starts), { target: { value: "2026-12-11T00:00" } });
    fireEvent.click(dialog().getByRole("button", { name: t.promotions.save }));
    expect(await promotions.findByText(t.promotions.saved)).toBeInTheDocument();
    expect(bodies(core, NEW_PROMOTION)[1]).toEqual({
      sale_price: 550_000,
      starts_at: "2026-12-10T17:00:00.000Z",
      ends_at: "2026-12-20T16:59:00.000Z",
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(active).not.toHaveAttribute("aria-invalid");
  });

  it("edits a promotion in Vietnam time and deletes one", async () => {
    const core = editor(
      stockedProduct({ price: 690_000 }),
      {
        [PROMOTIONS]: () => json(200, { items: [promotion()] }),
        [`PATCH /admin/promotions/${PROMOTION_ACTIVE}`]: () => json(200, promotion({ sale_price: 600_000 })),
        [`DELETE /admin/promotions/${PROMOTION_ACTIVE}`]: () => json(204),
      },
      ADMIN,
    );
    const promotions = await section(t.promotions.title);
    fireEvent.click(await promotions.findByRole("button", { name: "Sửa khuyến mãi 590.000đ" }));
    expect(dialog().getByLabelText(t.promotions.starts)).toHaveValue("2026-12-01T08:00");
    expect(dialog().getByLabelText(t.promotions.ends)).toHaveValue("2026-12-11T00:00");
    fireEvent.change(dialog().getByLabelText(t.promotions.salePrice), { target: { value: "600000" } });
    fireEvent.click(dialog().getByRole("button", { name: t.promotions.save }));
    expect(await promotions.findByText(t.promotions.saved)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === `PATCH /admin/promotions/${PROMOTION_ACTIVE}`)?.body).toEqual({
      sale_price: 600_000,
      starts_at: "2026-12-01T01:00:00.000Z",
      ends_at: "2026-12-10T17:00:00.000Z",
    });

    fireEvent.click(promotions.getByRole("button", { name: "Xóa khuyến mãi 590.000đ" }));
    fireEvent.click(dialog().getByRole("button", { name: t.promotions.deleteConfirm }));
    expect(await promotions.findByText(t.promotions.deleted)).toBeInTheDocument();
    expect(core.count(`DELETE /admin/promotions/${PROMOTION_ACTIVE}`)).toBe(1);
  });
});
