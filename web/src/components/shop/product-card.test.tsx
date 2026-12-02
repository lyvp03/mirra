// WCAT-01: the product card and its price.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  compareSizes,
  discountPercent,
  formatShortVnd,
  formatVnd,
} from "@/lib/catalog/format";
import { productBySlug } from "@/test/catalog";
import { fakeCore, GUEST_ROUTES } from "@/test/core";
import { renderApp } from "@/test/render";

import { ProductCard, type ProductCardProps } from "./product-card";

const show = (props: ProductCardProps, locale: "vi" | "en" = "vi") =>
  renderApp(<ProductCard {...props} />, fakeCore(GUEST_ROUTES), locale);

describe("ProductCard", () => {
  it("links to the product by its trade name, with the price in dong", () => {
    show({ product: productBySlug("linh-lan-dress") });

    const link = screen.getByRole("link", { name: "Linh Lan Dress" });
    expect(link).toHaveAttribute("href", "/products/linh-lan-dress");
    expect(screen.getByRole("heading", { level: 2 })).toContainElement(link);
    expect(screen.getByText("995.000đ")).toBeInTheDocument();
    expect(screen.getByText("Mirra")).toBeInTheDocument();
  });

  it("uses the same trade name in English", () => {
    show({ product: productBySlug("linh-lan-dress"), heading: "h3" }, "en");

    expect(screen.getByRole("heading", { level: 3 })).toHaveTextContent("Linh Lan Dress");
  });

  it("shows the whole first photo, as it is served", () => {
    const { container } = show({ product: productBySlug("linh-lan-dress") });

    const photo = container.querySelector("img")!;
    expect(photo).toHaveAttribute("src", "http://media.test/linh-lan-dress/0-0.svg");
    expect(photo).toHaveClass("object-contain");
    // The name beside it says what it is.
    expect(photo).toHaveAttribute("alt", "");
    expect(container.querySelectorAll("img")).toHaveLength(1);
  });

  it.each([
    ["Đen", "1-0", "/products/linh-lan-dress?color=%C4%90en"],
    // The API ignores the case of a colour name.
    ["xanh NAVY", "2-0", "/products/linh-lan-dress?color=Xanh+navy"],
  ])("shows the colour of the filter (%s) and opens the product on it", (color, file, address) => {
    const { container } = show({ product: productBySlug("linh-lan-dress"), color });

    expect(container.querySelector("img")).toHaveAttribute(
      "src",
      `http://media.test/linh-lan-dress/${file}.svg`,
    );
    expect(screen.getByRole("link")).toHaveAttribute("href", address);
  });

  it("stays on its first photo for a colour it does not come in", () => {
    const { container } = show({ product: productBySlug("linh-lan-dress"), color: "Hồng" });

    expect(container.querySelector("img")).toHaveAttribute(
      "src",
      "http://media.test/linh-lan-dress/0-0.svg",
    );
    expect(screen.getByRole("link")).toHaveAttribute("href", "/products/linh-lan-dress");
  });

  it("shows a promotion as two prices and a percentage", () => {
    const { container } = show({ product: productBySlug("may-silk-dress"), isNew: true });

    expect(screen.getByText("649.000đ")).toHaveTextContent("Giá khuyến mãi 649.000đ");
    const old = container.querySelector("s")!;
    expect(old).toHaveTextContent("945.000đ");
    expect(within(old.parentElement!).getByText("Giá gốc")).toHaveClass("sr-only");
    expect(screen.getByText("-31%")).toBeInTheDocument();
    // The discount badge takes the place of "new".
    expect(screen.queryByText("Mới")).not.toBeInTheDocument();
  });

  it("marks a new product and strikes no price without a promotion", () => {
    const { container } = show({ product: productBySlug("linh-lan-dress"), isNew: true });

    expect(screen.getByText("Mới")).toBeInTheDocument();
    expect(container.querySelector("s")).toBeNull();
    expect(screen.queryByText(/%/)).not.toBeInTheDocument();
  });

  it.each([
    ["a product that can be tried on", "linh-lan-dress", true, 1],
    ["try-on switched off", "linh-lan-dress", false, 0],
    ["a product that cannot", "thu-wool-coat", true, 0],
  ])("badges try-on for %s", (_name, slug, showTryOn, count) => {
    show({ product: productBySlug(slug), showTryOn });

    expect(screen.queryAllByText("Thử đồ AI")).toHaveLength(count);
  });

  it("keeps the try-on badge off the photo, beside the brand", () => {
    const { container } = show({ product: productBySlug("linh-lan-dress") });

    const badge = screen.getByText("Thử đồ AI");
    const photo = container.querySelector("img")!.parentElement!;
    // Not laid over the model: neither in the photo's frame nor in a layer above it.
    expect(photo.contains(badge)).toBe(false);
    expect(badge.closest(".absolute")).toBeNull();
    expect(badge.parentElement).toContainElement(screen.getByText("Mirra"));
  });
});

describe("catalog formats", () => {
  it("writes money the Vietnamese way", () => {
    expect(formatVnd(1_295_000)).toBe("1.295.000đ");
    expect(formatShortVnd(499_000)).toBe("499K");
    expect(formatShortVnd(1_200_000)).toBe("1.200K");
    expect(formatShortVnd(499_500)).toBe("499.500đ");
  });

  it("rounds a discount and ignores a price that is no discount", () => {
    expect(discountPercent(945_000, 649_000)).toBe(31);
    expect(discountPercent(945_000, null)).toBe(0);
    expect(discountPercent(945_000, 945_000)).toBe(0);
  });

  it("orders sizes as core does", () => {
    expect(["Freesize", "37", "XL", "S", "35", "M", "L"].sort(compareSizes)).toEqual([
      "S",
      "M",
      "L",
      "XL",
      "35",
      "37",
      "Freesize",
    ]);
  });
});
