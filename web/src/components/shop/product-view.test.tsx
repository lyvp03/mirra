// WCAT-03: colours, sizes, the low-stock line and the size chart of a product.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { productBySlug } from "@/test/catalog";
import { fakeCore, GUEST_ROUTES } from "@/test/core";
import { renderApp } from "@/test/render";
import { tryOnRoutes, withTryOn } from "@/test/tryon";

import { ProductView } from "./product-view";

// "Mua ngay" opens the checkout through the router (C5).
vi.mock("next/navigation", () => ({
  usePathname: () => "/products/linh-lan-dress",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const FREE_RULES = [
  { minSubtotal: 499_000, maxKm: 30 },
  { minSubtotal: 799_000, maxKm: null },
];

function show(slug: string, color?: string) {
  return renderApp(
    <ProductView
      wantedColor={color}
      product={productBySlug(slug)}
      breadcrumb={<nav aria-label="crumbs" />}
      freeRules={FREE_RULES}
    />,
    fakeCore(GUEST_ROUTES),
  );
}

const colors = () => within(screen.getByRole("group", { name: /^Màu sắc:/ }));
const sizes = () => within(screen.getByRole("group", { name: "Kích thước" }));
const size = (name: RegExp | string) => sizes().getByRole("radio", { name });
const photos = () =>
  within(screen.getByRole("list", { name: "Ảnh sản phẩm" }))
    .getAllByRole("img")
    .map((photo) => photo.getAttribute("src")!.replace("http://media.test/", ""));
const stockLine = () => screen.getByRole("status");

describe("product page", () => {
  it("opens on the colour of the first photo, with that colour's photos", () => {
    show("linh-lan-dress");

    // The trade name in both languages, the Vietnamese name under it (B4).
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/^Linh Lan Dress$/);
    expect(screen.getByText("Đầm Ngắn Linh Lan")).toHaveAttribute("lang", "vi");
    expect(screen.getByText("995.000đ")).toBeInTheDocument();
    expect(colors().getByRole("radio", { name: "Kem" })).toBeChecked();
    expect(screen.getByRole("group", { name: "Màu sắc: Kem" })).toBeInTheDocument();
    expect(photos()).toEqual(["linh-lan-dress/0-0.svg", "linh-lan-dress/0-1.svg"]);
    expect(sizes().getAllByRole("radio").filter((radio) => (radio as HTMLInputElement).checked))
      .toHaveLength(0);
    expect(stockLine()).toBeEmptyDOMElement();
  });

  it("shows the photos of the chosen colour", () => {
    show("linh-lan-dress");

    fireEvent.click(colors().getByRole("radio", { name: "Đen" }));

    expect(photos()).toEqual(["linh-lan-dress/1-0.svg"]);
    expect(screen.getByRole("group", { name: "Màu sắc: Đen" })).toBeInTheDocument();
  });

  it("strikes through and locks a sold-out size", () => {
    show("linh-lan-dress");

    expect(size("L, hết hàng")).toBeDisabled();
    expect(size("L, hết hàng").closest("label")).toHaveClass("has-disabled:line-through");
    expect(size("S")).toBeEnabled();

    fireEvent.click(colors().getByRole("radio", { name: "Đen" }));
    expect(size("M, hết hàng")).toBeDisabled();
    expect(size("L")).toBeEnabled();
  });

  it("says how few are left of a chosen size, only when few", () => {
    show("linh-lan-dress");

    fireEvent.click(size("S"));
    expect(stockLine()).toHaveTextContent("Chỉ còn 2 sản phẩm size S màu Kem");

    fireEvent.click(size("M"));
    expect(stockLine()).toBeEmptyDOMElement();
  });

  it("keeps the size across colours while that colour has it", () => {
    show("linh-lan-dress");
    fireEvent.click(size("M"));

    fireEvent.click(colors().getByRole("radio", { name: "Đen" }));
    expect(size("M, hết hàng")).not.toBeChecked();

    fireEvent.click(colors().getByRole("radio", { name: "Kem" }));
    expect(size("M")).toBeChecked();
  });

  it("keeps a sold-out colour viewable and says so", () => {
    show("linh-lan-dress");

    const navy = colors().getByRole("radio", { name: "Xanh navy, hết hàng" });
    expect(navy).toBeEnabled();
    fireEvent.click(navy);

    expect(photos()).toEqual(["linh-lan-dress/2-0.svg"]);
    expect(sizes().getAllByRole("radio").every((radio) => (radio as HTMLInputElement).disabled))
      .toBe(true);
  });

  it("chooses the only size by itself, and offers no chart to a bag", () => {
    show("kep-bag");

    expect(size("Freesize")).toBeChecked();
    expect(
      screen.queryByRole("button", { name: "Hướng dẫn chọn size" }),
    ).not.toBeInTheDocument();
  });

  it("describes the product, its delivery and returns", () => {
    show("may-silk-dress");

    expect(screen.getByText("Chất liệu: Lụa pha")).toBeInTheDocument();
    expect(screen.getByText(/chất vải mềm/)).toBeVisible();
    expect(screen.getByText("-31%")).toBeInTheDocument();
    expect(screen.getByText("Đổi hàng trong 7 ngày")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Vận chuyển và đổi trả" }));
    expect(
      screen.getByText("Freeship đơn từ 799.000đ trên mọi khoảng cách"),
    ).toBeVisible();
    expect(screen.getAllByText("Freeship đơn từ 499.000đ trong 30 km")).toHaveLength(2);
  });

  it("offers no try-on outside the shop frame, nor reviews yet", () => {
    show("linh-lan-dress");

    for (const missing of [/thử/i, /webcam/i, /Mirra/, /đánh giá/i]) {
      expect(screen.queryByRole("button", { name: missing })).not.toBeInTheDocument();
    }
  });

  it("offers the AI try-on of the colour shown inside the shop (C10)", async () => {
    renderApp(
      withTryOn(
        <ProductView product={productBySlug("linh-lan-dress")} breadcrumb={null} freeRules={[]} />,
      ),
      fakeCore(tryOnRoutes()),
    );

    const block = within(await screen.findByRole("region", { name: "Thử đồ AI" }));
    expect(await block.findByRole("button", { name: "Thử bằng ảnh" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: /đánh giá/i })).not.toBeInTheDocument();
  });

  it.each([
    ["Đen", "Đen", ["linh-lan-dress/1-0.svg"]],
    ["xanh NAVY", "Xanh navy", ["linh-lan-dress/2-0.svg"]],
    // A colour this product does not have: it opens as usual.
    ["Hồng", "Kem", ["linh-lan-dress/0-0.svg", "linh-lan-dress/0-1.svg"]],
  ])("opens on the colour asked for (%s)", (wanted, chosen, expected) => {
    show("linh-lan-dress", wanted);

    expect(colors().getByRole("radio", { name: new RegExp(`^${chosen}`) })).toBeChecked();
    expect(photos()).toEqual(expected);
  });

  it("swipes through the photos on mobile and shows one large photo from the desktop width", () => {
    show("linh-lan-dress");

    const list = screen.getByRole("list", { name: "Ảnh sản phẩm" });
    expect(list).toHaveClass("md:hidden");
    expect(screen.getByRole("button", { name: "Ảnh sau" })).toBeEnabled();
  });

  it.each(["linh-lan-dress", "may-silk-dress"])(
    "keeps every photo of %s no taller than the window",
    (slug) => {
      show(slug);
      const list = screen.getByRole("list", { name: "Ảnh sản phẩm" });
      const photo = within(list).getAllByRole("listitem")[0];

      // 4:5, so a height is limited through the width.
      expect(photo.className).toContain("md:max-w-[calc((100dvh-8rem)*0.8)]");
      expect(photo).toHaveClass("aspect-product");
    },
  );

  it("keeps a single photo flush with the left edge of the column", () => {
    show("linh-lan-dress", "Đen");

    const list = screen.getByRole("list", { name: "Ảnh sản phẩm" });
    expect(list).not.toHaveClass("md:grid-cols-2");
    expect(list.parentElement!.className).toContain("md:max-w-[calc((100dvh-8rem)*0.8)]");
    expect(list.parentElement).not.toHaveClass("md:mx-auto");
  });

  it("opens the product's size chart in a dialog", () => {
    show("linh-lan-dress");

    fireEvent.click(screen.getByRole("button", { name: "Hướng dẫn chọn size" }));

    const dialog = within(screen.getByRole("dialog", { name: "Hướng dẫn chọn size" }));
    expect(dialog.getByRole("table", { name: "Áo & đầm nữ" })).toBeInTheDocument();
    expect(
      dialog.getAllByRole("columnheader").map((cell) => cell.textContent),
    ).toEqual(["Size", "S", "M", "L"]);
    expect(dialog.getAllByRole("rowheader").map((cell) => cell.textContent)).toEqual([
      "Ngực",
      "Eo",
      "Mông",
      "Chiều cao",
      "Cân nặng",
    ]);
    expect(dialog.getByRole("row", { name: /^Eo/ })).toHaveTextContent("62-66");
    expect(dialog.getByText("Eo: vòng nhỏ nhất trên rốn.")).toBeInTheDocument();
    // A cross in the corner and the button at the foot both close it.
    expect(dialog.getByRole("button", { name: "Đóng" })).toBeInTheDocument();
    fireEvent.click(dialog.getByRole("button", { name: "Đóng bảng size" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Hướng dẫn chọn size" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Đóng" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("says how many of the product were sold, only when some were", () => {
    const { unmount } = show("linh-lan-dress");
    expect(screen.getByText(`Đã bán ${productBySlug("linh-lan-dress").sold_count}`))
      .toBeInTheDocument();
    unmount();

    renderApp(
      <ProductView
        product={{ ...productBySlug("linh-lan-dress"), sold_count: 0 }}
        breadcrumb={<nav aria-label="crumbs" />}
        freeRules={FREE_RULES}
      />,
      fakeCore(GUEST_ROUTES),
    );
    expect(screen.queryByText(/^Đã bán/)).not.toBeInTheDocument();
  });

  describe("the bar of buttons on a phone", () => {
    function windowOf(width: number) {
      const rem = (query: string) => Number(/min-width: ([\d.]+)rem/.exec(query)?.[1] ?? 0) * 16;
      Object.defineProperty(window, "matchMedia", {
        configurable: true,
        value: (query: string) => ({
          matches: width >= rem(query),
          addEventListener: () => {},
          removeEventListener: () => {},
        }),
      });
    }
    afterEach(() => {
      Reflect.deleteProperty(window, "matchMedia");
      vi.restoreAllMocks();
    });

    it("fixes the two buttons to the bottom below md and tells the chat button its height", async () => {
      windowOf(390);
      vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(76);
      const { unmount } = show("linh-lan-dress");

      const add = await screen.findByRole("button", { name: "Thêm vào giỏ" });
      expect(screen.getByRole("button", { name: "Mua ngay" })).toBeEnabled();
      expect(add.parentElement?.parentElement).toHaveClass("max-md:fixed", "max-md:bottom-0");
      await waitFor(() =>
        expect(document.documentElement.style.getPropertyValue("--bottom-bar")).toBe("76px"),
      );

      // The size is still asked for, in the bar itself.
      fireEvent.click(add);
      expect(await screen.findByRole("alert")).toHaveTextContent("Bạn chọn size trước nhé.");
      fireEvent.click(size("M"));
      expect(screen.getByRole("button", { name: "Thêm vào giỏ" })).toBeEnabled();

      unmount();
      expect(document.documentElement.style.getPropertyValue("--bottom-bar")).toBe("");
    });

    it("sets no bar height on a wider screen", async () => {
      windowOf(1024);
      show("linh-lan-dress");
      await screen.findByRole("button", { name: "Mua ngay" });
      expect(document.documentElement.style.getPropertyValue("--bottom-bar")).toBe("");
    });
  });
});
