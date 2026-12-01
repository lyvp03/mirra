// WCAT-02 and WCAT-04: the list sends every choice to the address, and says when it is empty.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NO_FILTERS, type CatalogFilters } from "@/lib/catalog/filters";
import { CATEGORIES } from "@/test/catalog";
import { fakeCore, GUEST_ROUTES } from "@/test/core";
import { renderApp } from "@/test/render";

import { ProductList } from "./product-list";

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
});

const TOPS = ["ao-so-mi-ao-kieu", "ao-thun-croptop", "ao-len-cardigan"];

function show(
  filters: Partial<CatalogFilters> = {},
  { total = 60, shown = 24, showTryOn = true } = {},
) {
  return renderApp(
    <ProductList
      filters={{ ...NO_FILTERS, ...filters }}
      categories={CATEGORIES}
      total={total}
      shown={shown}
      showTryOn={showTryOn}
    >
      <p>grid</p>
    </ProductList>,
    fakeCore(GUEST_ROUTES),
  );
}

const pushed = () => router.push.mock.lastCall?.[0] as string;
const button = (name: string) => screen.getByRole("button", { name });
const drawer = () => screen.getByRole("dialog", { name: "Bộ lọc" });

describe("toolbar", () => {
  it("counts the products", () => {
    show();

    expect(screen.getByText("60 sản phẩm")).toBeInTheDocument();
  });

  it("switches a filter on and off in the address", () => {
    show({ page: 3 });

    fireEvent.click(button("Đang giảm giá"));
    // A changed filter starts again at the first page.
    expect(router.push).toHaveBeenLastCalledWith("/products?on_sale=true", { scroll: false });

    fireEvent.click(button("Có thử đồ AI"));
    expect(pushed()).toBe("/products?try_on=true");
  });

  it("shows which filters are on", () => {
    show({ onSale: true, size: "S" });

    expect(button("Đang giảm giá")).toHaveAttribute("aria-pressed", "true");
    expect(button("Size: S")).toBeInTheDocument();
    fireEvent.click(button("Đang giảm giá"));
    expect(pushed()).toBe("/products?size=S");
  });

  it("hides try-on while it is switched off", () => {
    show({}, { showTryOn: false });

    expect(screen.queryByRole("button", { name: "Có thử đồ AI" })).not.toBeInTheDocument();
    fireEvent.click(button("LọcTất cả bộ lọc"));
    expect(within(drawer()).queryByLabelText("Có thử đồ AI")).not.toBeInTheDocument();
  });

  it("changes the order", () => {
    show({ categories: ["quan"] });

    fireEvent.change(screen.getByRole("combobox", { name: "Sắp xếp:" }), {
      target: { value: "price" },
    });

    expect(pushed()).toBe("/products?category=quan&sort=price");
  });

  it("remembers the number of columns in this browser", () => {
    const { container } = show();
    expect(container.querySelector("[data-columns]")).toHaveAttribute("data-columns", "6");

    fireEvent.click(button("4 cột"));

    expect(container.querySelector("[data-columns]")).toHaveAttribute("data-columns", "4");
    expect(button("4 cột")).toHaveAttribute("aria-pressed", "true");
    expect(localStorage.getItem("mirra.columns")).toBe("4");
    expect(router.push).not.toHaveBeenCalled();
  });
});

describe("applied filters", () => {
  it("lists them, and takes one or all off", () => {
    show({
      q: "lụa",
      categories: ["quan", "chan-vay"],
      color: "kem",
      priceMin: 200_000,
      priceMax: 500_000,
      inStock: true,
    });

    const labels = within(screen.getByRole("list"))
      .getAllByRole("button")
      .map((chip) => chip.textContent);
    expect(labels).toEqual([
      "Quần",
      "Chân váy",
      "Màu: Kem",
      "Giá 200.000đ – 500.000đ",
      "Còn hàng",
    ]);

    fireEvent.click(button("Bỏ lọc Quần"));
    expect(pushed()).toBe(
      "/products?q=l%E1%BB%A5a&category=chan-vay&color=kem&price_min=200000&price_max=500000&in_stock=true",
    );
    // The chip is gone next render; the focus waits on a button that stays.
    expect(button("LọcTất cả bộ lọc".replace("Lọc", "Lọc (5)"))).toHaveFocus();

    fireEvent.click(button("Xóa tất cả"));
    expect(pushed()).toBe("/products?q=l%E1%BB%A5a");
  });

  it.each([
    ["one category", ["quan"]],
    ["the tops", TOPS],
  ])("keeps %s as the page it is", (_name, categories) => {
    show({ categories, size: "M" });

    expect(within(screen.getByRole("list")).getAllByRole("button")).toHaveLength(1);
    fireEvent.click(button("Xóa tất cả"));
    expect(pushed()).toBe(`/products?category=${categories.join(",")}`);
  });
});

describe("filter drawer", () => {
  it("collects choices and applies them together", async () => {
    show({ q: "đầm" });
    const opener = button("LọcTất cả bộ lọc");
    opener.focus();
    fireEvent.click(opener);
    const dialog = within(drawer());

    fireEvent.click(dialog.getByLabelText("Giá thấp đến cao"));
    fireEvent.click(dialog.getByLabelText("Đầm & váy liền"));
    fireEvent.click(dialog.getByLabelText("Chân váy"));
    fireEvent.click(dialog.getByLabelText("M"));
    fireEvent.click(dialog.getByLabelText("Đen"));
    fireEvent.click(dialog.getByLabelText("Còn hàng"));
    // Arrow keys move the price thumbs by one step.
    fireEvent.keyDown(dialog.getByRole("slider", { name: "Giá thấp nhất" }), {
      key: "ArrowRight",
    });
    expect(router.push).not.toHaveBeenCalled();

    fireEvent.click(dialog.getByRole("button", { name: "Xem kết quả" }));

    expect(Object.fromEntries(new URL(pushed(), "http://shop.test").searchParams)).toEqual({
      q: "đầm",
      category: "dam-vay-lien,chan-vay",
      color: "Đen",
      size: "M",
      price_min: "50000",
      in_stock: "true",
      sort: "price",
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(opener).toHaveFocus();
  });

  it("forgets the choices when it is closed", async () => {
    show();
    fireEvent.click(button("LọcTất cả bộ lọc"));
    fireEvent.click(within(drawer()).getByLabelText("M"));

    fireEvent.keyDown(drawer(), { key: "Escape" });

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(router.push).not.toHaveBeenCalled();
    fireEvent.click(button("LọcTất cả bộ lọc"));
    expect(within(drawer()).getByLabelText("Mọi size")).toBeChecked();
  });

  it("opens at the part its button names", async () => {
    show({ color: "Đỏ đô" });

    fireEvent.click(button("Màu: Đỏ đô"));

    // A colour outside the fixed list stays chosen.
    const chosen = within(drawer()).getByLabelText("Đỏ đô");
    expect(chosen).toBeChecked();
    await waitFor(() => expect(chosen).toHaveFocus());
  });

  it("clears every filter but the search words", () => {
    show({ q: "đầm", size: "S", onSale: true, sort: "price" });
    fireEvent.click(button("LọcTất cả bộ lọc".replace("Lọc", "Lọc (2)")));

    fireEvent.click(within(drawer()).getByRole("button", { name: "Xóa lọc" }));

    expect(pushed()).toBe("/products?q=%C4%91%E1%BA%A7m");
  });
});

describe("load more", () => {
  it("replaces the address with one page more, keeping the place on the screen", () => {
    show({ onSale: true, page: 1 });
    expect(screen.getByText("Đã xem 24 / 60 sản phẩm")).toBeInTheDocument();
    const more = screen.getByRole("link", { name: "Xem thêm sản phẩm" });
    expect(more).toHaveAttribute("href", "/products?on_sale=true&page=2");

    fireEvent.click(more);

    expect(router.replace).toHaveBeenCalledWith("/products?on_sale=true&page=2", {
      scroll: false,
    });
    expect(router.push).not.toHaveBeenCalled();
  });

  it("is not offered when everything is shown", () => {
    show({}, { total: 20, shown: 20 });

    expect(screen.queryByRole("link", { name: "Xem thêm sản phẩm" })).not.toBeInTheDocument();
  });
});

describe("empty list", () => {
  const empty = { total: 0, shown: 0 };

  it("suggests removing the filters", () => {
    show({ categories: ["quan"], size: "XL" }, empty);

    expect(screen.queryByText("grid")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Không tìm thấy sản phẩm" })).toBeInTheDocument();
    fireEvent.click(button("Bỏ bộ lọc"));
    expect(pushed()).toBe("/products?category=quan");
  });

  it("suggests other words and the categories after a search", () => {
    show({ q: "váy ngủ" }, empty);

    expect(screen.getByText(/Không tìm thấy sản phẩm cho "váy ngủ"/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Quần" })).toHaveAttribute(
      "href",
      "/products?category=quan",
    );
    expect(screen.getByRole("link", { name: "Xem tất cả sản phẩm" })).toHaveAttribute(
      "href",
      "/products",
    );
    expect(screen.queryByRole("button", { name: "Bỏ bộ lọc" })).not.toBeInTheDocument();
  });

  it("says a category has nothing yet", () => {
    show({ categories: ["jumpsuit"] }, empty);

    expect(screen.getByText("Danh mục này chưa có sản phẩm.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Xem tất cả sản phẩm" })).toBeInTheDocument();
  });
});
