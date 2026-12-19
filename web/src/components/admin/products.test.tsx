// WPRD-01..02: the product list A03 with its filters in the address, and the new product A04
// filled from the AI draft (success, DRAFT_FAILED, AI_BUDGET_EXCEEDED), against a fake core-api
// and ai-service (plan C8 sections 2 and 5).
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeCore, json, problem, signedInRoutes, type Call } from "@/test/core";
import { pageOf, STAFF } from "@/test/admin";
import { CATEGORIES } from "@/test/catalog";
import { DRAFT, newProduct, PRODUCT_ID, productRow, SIZE_CHARTS } from "@/test/products";
import { renderApp } from "@/test/render";
import type { ProductFilter } from "@/lib/admin/catalog";

import vi_ from "../../../messages/vi.json";
import { NewProductScreen } from "./product-editor";
import { ProductsTable } from "./products-table";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/products",
  useRouter: () => navigation,
}));

// The browser's decoding of a picked photo, by file name.
const pixels = vi.hoisted(() => new Map<string, { width: number; height: number }>());
vi.mock("@/lib/admin/image-file", () => ({
  readImageSize: async (file: File) => pixels.get(file.name) ?? null,
  previewUrl: (file: File) => `blob:${file.name}`,
  revokePreview: () => undefined,
}));

const t = vi_.admin.products;
const errors = vi_.errors;
const LIST = "GET /admin/products?page=1&page_size=20";
const DRAFT_ROUTE = "POST /ai/v1/product-drafts";
const CREATE = "POST /admin/products";
const UPLOAD = `POST /admin/products/${PRODUCT_ID}/images`;

const base = {
  ...signedInRoutes(STAFF),
  "GET /categories": () => json(200, { items: CATEGORIES }),
  "GET /admin/size-charts": () => json(200, { items: SIZE_CHARTS }),
};
const body = (core: ReturnType<typeof fakeCore>, route: string) =>
  core.calls.find((call: Call) => call.route === route)?.body;
const form = (core: ReturnType<typeof fakeCore>, route: string, index = 0) =>
  core.calls.filter((call: Call) => call.route === route)[index]?.init.body as FormData;
const png = (name: string, bytes = 1000) => new File([new Uint8Array(bytes)], name, { type: "image/png" });

afterEach(() => {
  navigation.push.mockReset();
  pixels.clear();
});

describe("the product list A03 (WPRD-01)", () => {
  it("lists every product with its photo, names, price, status, try-on, AI mark and stock", async () => {
    const core = fakeCore({
      ...base,
      [LIST]: () =>
        json(
          200,
          pageOf(
            [
              productRow({
                id: "p-1",
                name: "Lily Mini Dress",
                name_vi: "Đầm mini trắng",
                status: "PUBLISHED",
                price: 690_000,
                sale_price: 590_000,
                try_on_enabled: true,
                ai_generated: true,
                variant_count: 2,
                stock_total: 9,
                thumbnail_url: "http://media.test/p-1.webp",
              }),
              productRow(),
            ],
            1,
            20,
            41,
          ),
        ),
    });
    renderApp(<ProductsTable filter={{ unpriced: false, page: 1 }} />, core);

    const table = within(await screen.findByRole("table", { name: t.table }));
    const [first, second] = table.getAllByRole("row").slice(1);
    expect(within(first).getByText("Lily Mini Dress")).toBeInTheDocument();
    expect(within(first).getByText("Đầm mini trắng")).toBeInTheDocument();
    expect(within(first).getByText(t.aiGenerated)).toBeInTheDocument();
    expect(within(first).getByText("590.000đ")).toBeInTheDocument();
    expect(within(first).getByText("Giá gốc 690.000đ")).toBeInTheDocument();
    expect(within(first).getByText(t.status.PUBLISHED)).toBeInTheDocument();
    expect(within(first).getByText(t.tryOnOn)).toBeInTheDocument();
    expect(within(first).getByText("2 biến thể · tồn 9")).toBeInTheDocument();
    // A decorative thumbnail (alt=""): the name is beside it.
    expect(first.querySelector("img")).toHaveAttribute("src", "http://media.test/p-1.webp");
    expect(within(first).getByRole("link", { name: "Sửa Lily Mini Dress" })).toHaveAttribute("href", "/admin/products/p-1");
    expect(within(second).getByText(t.noPrice)).toBeInTheDocument();
    expect(within(second).getByText(t.status.HIDDEN)).toBeInTheDocument();
    expect(within(second).getByText(t.noPhoto)).toBeInTheDocument();
    expect(within(second).queryByText(t.aiGenerated)).not.toBeInTheDocument();

    expect(screen.getByRole("link", { name: t.add })).toHaveAttribute("href", "/admin/products/new");
    const pages = within(screen.getByRole("navigation", { name: vi_.admin.pagination }));
    expect(pages.getByRole("link", { name: vi_.admin.next })).toHaveAttribute("href", "/admin/products?page=2");
    const tabs = within(screen.getByRole("navigation", { name: t.statusTabs }));
    expect(tabs.getByRole("link", { name: t.all })).toHaveAttribute("aria-current", "page");
    expect(tabs.getByRole("link", { name: t.status.HIDDEN })).toHaveAttribute("href", "/admin/products?status=HIDDEN");
  });

  it("puts the search, the category and 'no price yet' into the address", async () => {
    const core = fakeCore({ ...base, [LIST]: () => json(200, pageOf([productRow()])) });
    renderApp(<ProductsTable filter={{ unpriced: false, page: 1 }} />, core);
    await screen.findByRole("table", { name: t.table });

    const category = screen.getByRole("combobox", { name: t.category });
    await within(category).findByRole("option", { name: "Đầm & váy liền" });
    fireEvent.change(category, { target: { value: "dam-vay-lien" } });
    expect(category).toHaveValue("dam-vay-lien");
    expect(navigation.push).toHaveBeenLastCalledWith("/admin/products?category=dam-vay-lien");

    // The address has not caught up yet (the filter prop is unchanged): the next change keeps
    // the category picked a moment ago instead of dropping it.
    const unpriced = screen.getByRole("checkbox", { name: t.unpricedOnly });
    fireEvent.click(unpriced);
    expect(unpriced).toBeChecked();
    expect(navigation.push).toHaveBeenLastCalledWith("/admin/products?category=dam-vay-lien&priced=false");
    const tabs = within(screen.getByRole("navigation", { name: t.statusTabs }));
    expect(tabs.getByRole("link", { name: t.status.PUBLISHED })).toHaveAttribute(
      "href",
      "/admin/products?category=dam-vay-lien&status=PUBLISHED&priced=false",
    );

    fireEvent.change(category, { target: { value: "" } });
    expect(category).toHaveValue("");
    expect(navigation.push).toHaveBeenLastCalledWith("/admin/products?priced=false");

    fireEvent.change(screen.getByRole("searchbox", { name: t.search }), { target: { value: " linen " } });
    fireEvent.click(screen.getByRole("button", { name: t.searchButton }));
    expect(navigation.push).toHaveBeenLastCalledWith("/admin/products?q=linen&priced=false");
  });

  it("follows the address again once it changes", async () => {
    const core = fakeCore({
      ...base,
      "GET /admin/products?priced=false&page=1&page_size=20": () => json(200, pageOf([productRow()])),
      "GET /admin/products?category=ao-khoac&page=1&page_size=20": () => json(200, pageOf([])),
    });
    let navigate: (filter: ProductFilter) => void = () => undefined;
    function Address() {
      const [filter, setFilter] = useState<ProductFilter>({ unpriced: true, page: 1 });
      navigate = setFilter;
      return <ProductsTable filter={filter} />;
    }
    renderApp(<Address />, core);
    await screen.findByRole("table", { name: t.table });
    const category = screen.getByRole("combobox", { name: t.category });
    await within(category).findByRole("option", { name: "Áo khoác" });
    expect(screen.getByRole("checkbox", { name: t.unpricedOnly })).toBeChecked();

    act(() => navigate({ category: "ao-khoac", unpriced: false, page: 1 }));
    expect(category).toHaveValue("ao-khoac");
    expect(screen.getByRole("checkbox", { name: t.unpricedOnly })).not.toBeChecked();
    expect(await screen.findByText(t.empty)).toBeInTheDocument();
  });

  it("asks core with every filter of the address and keeps them when the status changes", async () => {
    const route = "GET /admin/products?q=linen&category=dam-vay-lien&status=HIDDEN&priced=false&page=2&page_size=20";
    const core = fakeCore({ ...base, [route]: () => json(200, pageOf([], 2, 20, 0)) });
    renderApp(
      <ProductsTable filter={{ q: "linen", category: "dam-vay-lien", status: "HIDDEN", unpriced: true, page: 2 }} />,
      core,
    );

    expect(await screen.findByText(t.empty)).toBeInTheDocument();
    expect(core.count(route)).toBe(1);
    expect(screen.getByRole("checkbox", { name: t.unpricedOnly })).toBeChecked();
    expect(screen.getByRole("searchbox", { name: t.search })).toHaveValue("linen");
    const tabs = within(screen.getByRole("navigation", { name: t.statusTabs }));
    expect(tabs.getByRole("link", { name: t.status.HIDDEN })).toHaveAttribute("aria-current", "page");
    expect(tabs.getByRole("link", { name: t.status.PUBLISHED })).toHaveAttribute(
      "href",
      "/admin/products?q=linen&category=dam-vay-lien&status=PUBLISHED&priced=false",
    );
    expect(screen.getByRole("link", { name: t.clear })).toHaveAttribute(
      "href",
      "/admin/products?category=dam-vay-lien&status=HIDDEN&priced=false",
    );
  });
});

describe("a new product from the AI draft (WPRD-02)", () => {
  async function pickPhotos(files: File[]) {
    fireEvent.change(screen.getByLabelText(t.draft.photos), { target: { files } });
    await screen.findByRole("list", { name: t.draft.picked });
  }

  it("fills the form from the photos, marks what the AI wrote, creates and reuses the 4:5 photo", async () => {
    const core = fakeCore({
      ...base,
      [DRAFT_ROUTE]: () => json(200, DRAFT),
      [CREATE]: () => json(201, newProduct({ ai_generated: true })),
      [UPLOAD]: () => json(201, { id: "img-1", url: "http://media.test/x.webp", color: null, kind: "MODEL", position: 0, is_tryon_reference: false }),
    });
    pixels.set("front.png", { width: 720, height: 900 });
    pixels.set("tall.png", { width: 720, height: 960 });
    renderApp(<NewProductScreen />, core);
    await screen.findByRole("option", { name: "Đầm & váy liền" });

    await pickPhotos([png("front.png"), png("tall.png")]);
    fireEvent.change(screen.getByRole("textbox", { name: t.draft.note }), { target: { value: "chất linen" } });
    fireEvent.click(screen.getByRole("button", { name: t.draft.submit }));

    expect(await screen.findByText(t.draft.done)).toBeInTheDocument();
    const sent = form(core, DRAFT_ROUTE);
    expect(sent.getAll("images").map((file) => (file as File).name)).toEqual(["front.png", "tall.png"]);
    expect(sent.get("note")).toBe("chất linen");
    // FormData is sent as it is: the browser writes the multipart boundary.
    const headers = core.calls.find((call) => call.route === DRAFT_ROUTE)!.init.headers as Record<string, string>;
    expect(headers["Content-Type"]).toBeUndefined();
    expect(headers.Authorization).toMatch(/^Bearer /);

    expect(screen.getByText("Màu AI gợi ý: Kem, Xanh rêu. Bạn dùng khi thêm biến thể sau khi tạo.")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: t.info.name })).toHaveValue(DRAFT.name);
    expect(screen.getByRole("textbox", { name: t.info.nameVi })).toHaveValue(DRAFT.name_vi);
    expect(screen.getByRole("textbox", { name: t.info.description })).toHaveValue(DRAFT.description);
    expect(screen.getByRole("combobox", { name: t.info.category })).toHaveValue("dam-vay-lien");
    expect(screen.getByRole("textbox", { name: t.info.material })).toHaveValue("");
    expect(screen.getAllByText(t.info.aiMark)).toHaveLength(4);

    // A field the staff member changes is theirs now.
    fireEvent.change(screen.getByRole("textbox", { name: t.info.name }), { target: { value: "Linen Shirt Dress II" } });
    expect(screen.getAllByText(t.info.aiMark)).toHaveLength(3);

    fireEvent.click(screen.getByRole("checkbox", { name: t.draft.reuse }));
    expect(screen.getByText("1 ảnh không đúng 4:5 hoặc quá nhỏ nên sẽ không được dùng.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: t.info.create }));

    await waitFor(() =>
      expect(navigation.push).toHaveBeenCalledWith(`/admin/products/${PRODUCT_ID}?created=1`),
    );
    expect(body(core, CREATE)).toEqual({
      name: "Linen Shirt Dress II",
      name_vi: DRAFT.name_vi,
      category: "dam-vay-lien",
      description: DRAFT.description,
      ai_generated: true,
    });
    expect(core.count(UPLOAD)).toBe(1);
    const photo = form(core, UPLOAD);
    expect((photo.get("file") as File).name).toBe("front.png");
    expect(photo.get("kind")).toBe("MODEL");
    expect(photo.get("color")).toBeNull();
  });

  it("says why no draft came: DRAFT_FAILED, AI_BUDGET_EXCEEDED; the form stays as it was", async () => {
    let answer = problem(502, "DRAFT_FAILED");
    const core = fakeCore({ ...base, [DRAFT_ROUTE]: () => answer });
    renderApp(<NewProductScreen />, core);

    fireEvent.click(screen.getByRole("button", { name: t.draft.submit }));
    expect(screen.getByText(t.draft.none)).toBeInTheDocument();
    expect(core.count(DRAFT_ROUTE)).toBe(0);

    await pickPhotos([png("front.png")]);
    fireEvent.click(screen.getByRole("button", { name: t.draft.submit }));
    expect(await screen.findByText(errors.DRAFT_FAILED)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: t.info.name })).toHaveValue("");
    expect(screen.queryByText(t.info.aiMark)).not.toBeInTheDocument();

    answer = problem(503, "AI_BUDGET_EXCEEDED");
    fireEvent.click(screen.getByRole("button", { name: t.draft.submit }));
    expect(await screen.findByText(errors.AI_BUDGET_EXCEEDED)).toBeInTheDocument();

    answer = problem(400, "INVALID_PERSON_PHOTO");
    fireEvent.click(screen.getByRole("button", { name: t.draft.submit }));
    expect(await screen.findByText(t.draft.personPhoto)).toBeInTheDocument();
    expect(core.count(DRAFT_ROUTE)).toBe(3);
  });

  it("refuses more than 4 photos and a file that is not an image before asking", async () => {
    const core = fakeCore(base);
    renderApp(<NewProductScreen />, core);

    fireEvent.change(screen.getByLabelText(t.draft.photos), {
      target: { files: [png("1.png"), png("2.png"), png("3.png"), png("4.png"), png("5.png")] },
    });
    expect(await screen.findByText(t.draft.tooMany)).toBeInTheDocument();
    // Pressing the button does not turn "too many" into "none".
    fireEvent.click(screen.getByRole("button", { name: t.draft.submit }));
    expect(screen.getByText(t.draft.tooMany)).toBeInTheDocument();
    expect(screen.queryByText(t.draft.none)).not.toBeInTheDocument();

    await pickPhotos([new File(["x"], "a.gif", { type: "image/gif" })]);
    expect(screen.getByText(vi_.admin.products.images.problems.type)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: t.draft.submit }));
    expect(core.count(DRAFT_ROUTE)).toBe(0);
  });

  it("checks the form like core and shows a taken slug by its field", async () => {
    const core = fakeCore({ ...base, [CREATE]: () => problem(409, "SLUG_TAKEN") });
    renderApp(<NewProductScreen />, core);
    await screen.findByRole("option", { name: "Đầm & váy liền" });

    fireEvent.click(screen.getByRole("button", { name: t.info.create }));
    expect(screen.getByRole("textbox", { name: t.info.name })).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText(t.validation.nameRequired)).toBeInTheDocument();
    expect(screen.getByText(t.validation.categoryRequired)).toBeInTheDocument();
    expect(screen.getByText(t.validation.descriptionRequired)).toBeInTheDocument();
    expect(core.count(CREATE)).toBe(0);

    fireEvent.change(screen.getByRole("textbox", { name: t.info.name }), { target: { value: "Linen Shirt Dress" } });
    fireEvent.change(screen.getByRole("textbox", { name: t.info.slug }), { target: { value: "Đầm Linen" } });
    fireEvent.change(screen.getByRole("combobox", { name: t.info.category }), { target: { value: "dam-vay-lien" } });
    fireEvent.change(screen.getByRole("combobox", { name: t.info.sizeChart }), { target: { value: SIZE_CHARTS[0].id } });
    fireEvent.change(screen.getByRole("textbox", { name: t.info.description }), { target: { value: "Mô tả" } });
    fireEvent.click(screen.getByRole("button", { name: t.info.create }));
    expect(screen.getByText(t.validation.slugInvalid)).toBeInTheDocument();
    expect(core.count(CREATE)).toBe(0);

    fireEvent.change(screen.getByRole("textbox", { name: t.info.slug }), { target: { value: "dam-linen" } });
    fireEvent.click(screen.getByRole("button", { name: t.info.create }));
    expect(await screen.findByText(t.validation.slugTaken)).toBeInTheDocument();
    expect(body(core, CREATE)).toEqual({
      name: "Linen Shirt Dress",
      slug: "dam-linen",
      category: "dam-vay-lien",
      size_chart_id: SIZE_CHARTS[0].id,
      description: "Mô tả",
      ai_generated: false,
    });
    expect(navigation.push).not.toHaveBeenCalled();
  });
});
