// WCAT-01: the product card and its price; its swatches and the quick add of its hover bar.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Header } from "@/components/shop/header";
import { memoryGuestStorage } from "@/lib/cart/guest";
import {
  compareSizes,
  discountPercent,
  formatShortVnd,
  formatVnd,
} from "@/lib/catalog/format";
import { productBySlug } from "@/test/catalog";
import { CUSTOMER, fakeCore, GUEST_ROUTES, json, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import {
  FIRST_PHOTO_MS,
  HOVER_PHOTO_MS,
  ProductCard,
  type ProductCardProps,
} from "./product-card";

vi.mock("next/navigation", () => ({
  usePathname: () => "/products",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const show = (props: ProductCardProps, locale: "vi" | "en" = "vi") =>
  renderApp(<ProductCard {...props} />, fakeCore(GUEST_ROUTES), locale);

const dress = productBySlug("linh-lan-dress");
const idOf = (color: string, size: string) =>
  dress.variants.find((item) => item.color === color && item.size === size)!.id;
const catalogRoutes = {
  "GET /products/linh-lan-dress": () => json(200, dress),
  "GET /products/kep-bag": () => json(200, productBySlug("kep-bag")),
};
const swatch = (name: string) => screen.getByRole("button", { name });
// The bar comes once the session is known (a guest, a Customer): never for Staff.
const sizes = async () =>
  within(await screen.findByRole("group", { name: /^Chọn size để thêm/ }));
const bag = (name = "Linh Lan Dress") =>
  screen.findByRole("button", { name: `Thêm ${name} vào giỏ` });

describe("ProductCard", () => {
  it("links to the product by its trade name, with the price in dong", () => {
    show({ product: productBySlug("linh-lan-dress") });

    const link = screen.getByRole("link", { name: "Linh Lan Dress" });
    expect(link).toHaveAttribute("href", "/products/linh-lan-dress");
    expect(screen.getByRole("heading", { level: 2 })).toContainElement(link);
    expect(screen.getByText("995.000đ")).toBeInTheDocument();
    expect(screen.queryByText("Mirra")).not.toBeInTheDocument();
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

  it("keeps its badge above the photos, which stack at z-1 as the next one fades in", () => {
    show({ product: productBySlug("may-silk-dress"), isNew: true });

    const badge = screen.getByText("-31%");
    // A badge sunk under the second photo was the bug: its box must out-stack them.
    expect(badge.parentElement).toHaveClass("z-20");
    // A discount is red, a new product wine: the two are told apart at a glance.
    expect(badge).toHaveClass("bg-sale");
  });

  it("tells a new product by a wine badge", () => {
    show({ product: productBySlug("linh-lan-dress"), isNew: true });

    expect(screen.getByText("Mới")).toHaveClass("bg-wine");
  });

  it.each([
    ["a product that can be tried on", "linh-lan-dress", true],
    ["try-on switched off", "linh-lan-dress", false],
    ["a product that cannot", "thu-wool-coat", true],
  ])("carries no try-on badge or brand line for %s", (_name, slug, showTryOn) => {
    show({ product: productBySlug(slug), showTryOn });

    // The product page says it can be tried on; the list does not repeat it on every card.
    expect(screen.queryByText("Thử đồ AI")).not.toBeInTheDocument();
    expect(screen.queryByText("Mirra")).not.toBeInTheDocument();
  });
});

describe("the colours of a card", () => {
  it("shows every colour as a swatch, in the product's order, sold-out ones said so", () => {
    show({ product: dress });

    const group = within(screen.getByRole("group", { name: "Màu của Linh Lan Dress" }));
    const names = group.getAllByRole("button").map((button) => button.getAttribute("aria-label"));
    expect(names).toEqual(["Kem", "Đen", "Xanh navy, hết hàng"]);
    expect(group.getByRole("button", { name: "Kem" })).toHaveAttribute("aria-pressed", "true");
    expect(group.getByRole("button", { name: "Đen" })).toHaveAttribute("aria-pressed", "false");
    // The dot carries the colour; the name is in the label, not in the colour alone.
    expect(group.getByRole("button", { name: "Đen" }).firstElementChild).toHaveStyle({
      backgroundColor: "#1a1a1a",
    });
  });

  it("switches the photo and the link to the colour clicked, staying on the page", () => {
    const { container } = show({ product: dress });

    fireEvent.click(swatch("Đen"));

    expect(container.querySelector("img")).toHaveAttribute(
      "src",
      "http://media.test/linh-lan-dress/1-0.svg",
    );
    expect(screen.getByRole("link")).toHaveAttribute(
      "href",
      "/products/linh-lan-dress?color=%C4%90en",
    );
    expect(swatch("Đen")).toHaveAttribute("aria-pressed", "true");
    expect(swatch("Kem")).toHaveAttribute("aria-pressed", "false");
  });

  it("marks the colour of the filter as chosen", () => {
    show({ product: dress, color: "xanh NAVY" });

    expect(swatch("Xanh navy, hết hàng")).toHaveAttribute("aria-pressed", "true");
  });

  it("pages through the photos of a colour that has several, and starts again on another", () => {
    const { container } = show({ product: dress });
    const photo = () => container.querySelector("img")!.getAttribute("src");

    fireEvent.click(screen.getByRole("button", { name: "Ảnh sau" }));
    expect(photo()).toBe("http://media.test/linh-lan-dress/0-1.svg");
    fireEvent.click(screen.getByRole("button", { name: "Ảnh sau" }));
    expect(photo()).toBe("http://media.test/linh-lan-dress/0-0.svg");
    fireEvent.click(screen.getByRole("button", { name: "Ảnh trước" }));
    expect(photo()).toBe("http://media.test/linh-lan-dress/0-1.svg");

    // Black has one photo: nothing to page through.
    fireEvent.click(swatch("Đen"));
    expect(photo()).toBe("http://media.test/linh-lan-dress/1-0.svg");
    expect(screen.queryByRole("button", { name: "Ảnh sau" })).not.toBeInTheDocument();
  });

  describe("with the mouse resting on the photo", () => {
    // The photo in front, and those drawn at all (the one before stays whole beneath it).
    const front = (container: HTMLElement) =>
      container.querySelector("img.z-\\[1\\]")?.getAttribute("src");
    const drawn = (container: HTMLElement) =>
      [...container.querySelectorAll("img")]
        .filter((img) => !img.classList.contains("opacity-0"))
        .map((img) => img.getAttribute("src"));
    const file = (name: string) => `http://media.test/linh-lan-dress/${name}.svg`;
    // jsdom lays nothing out: the photo is the box 0..100 x 0..125, the text below it. The mouse
    // moves over the link, whose cover lies over the whole card, as a real one does.
    function card() {
      const shown = show({ product: dress });
      const box = shown.container.querySelector("img")!.parentElement!;
      vi.spyOn(box, "getBoundingClientRect").mockReturnValue(
        { left: 0, top: 0, right: 100, bottom: 125 } as DOMRect,
      );
      const move = (y: number, pointerType = "mouse") =>
        fireEvent.pointerMove(screen.getByRole("link"), { pointerType, clientX: 50, clientY: y });
      return { ...shown, overPhoto: () => move(60), overText: () => move(160), move };
    }

    it("fades the next photo in over the one before, then moves on by itself", () => {
      try {
        vi.useFakeTimers();
        const { container, overPhoto } = card();
        overPhoto();
        // Every photo of the colour starts loading; the first stays until the next is there.
        expect(container.querySelectorAll("img")).toHaveLength(2);
        expect(front(container)).toBe(file("0-0"));

        const fades = () => container.querySelector("img.z-\\[1\\]")!.className.includes("photo-in");
        expect(fades()).toBe(false); // the page opens on its photo, with no fade

        act(() => vi.advanceTimersByTime(FIRST_PHOTO_MS));
        expect(front(container)).toBe(file("0-1"));
        expect(drawn(container)).toEqual([file("0-0"), file("0-1")]);
        expect(fades()).toBe(true);
        act(() => vi.advanceTimersByTime(HOVER_PHOTO_MS));
        expect(front(container)).toBe(file("0-0"));
      } finally {
        vi.useRealTimers();
      }
    });

    it("gives the photo of an arrow its full time, also when clicked before the first change", () => {
      try {
        vi.useFakeTimers();
        const { container, overPhoto } = card();
        overPhoto(); // on its way to the arrow: the first change by itself is still to come
        fireEvent.click(screen.getByRole("button", { name: "Ảnh sau" }));
        expect(front(container)).toBe(file("0-1"));
        act(() => vi.advanceTimersByTime(HOVER_PHOTO_MS - 1));
        expect(front(container)).toBe(file("0-1"));

        // Clicked again while the photos take turns: its time starts anew.
        fireEvent.click(screen.getByRole("button", { name: "Ảnh sau" }));
        act(() => vi.advanceTimersByTime(HOVER_PHOTO_MS - 1));
        expect(front(container)).toBe(file("0-0"));
        act(() => vi.advanceTimersByTime(1));
        expect(front(container)).toBe(file("0-1"));
      } finally {
        vi.useRealTimers();
      }
    });

    it("pages only over the photo: the name and swatches below leave it, and so does leaving", () => {
      try {
        vi.useFakeTimers();
        const { container, overPhoto, overText } = card();
        overText();
        act(() => vi.advanceTimersByTime(HOVER_PHOTO_MS * 3));
        expect(front(container)).toBe(file("0-0"));

        overPhoto();
        act(() => vi.advanceTimersByTime(FIRST_PHOTO_MS));
        expect(front(container)).toBe(file("0-1"));
        overText();
        expect(front(container)).toBe(file("0-0"));
        act(() => vi.advanceTimersByTime(HOVER_PHOTO_MS * 3));
        expect(front(container)).toBe(file("0-0"));

        overPhoto();
        act(() => vi.advanceTimersByTime(FIRST_PHOTO_MS));
        fireEvent.pointerLeave(screen.getByRole("link"), { pointerType: "mouse" });
        expect(front(container)).toBe(file("0-0"));
      } finally {
        vi.useRealTimers();
      }
    });

    it("leaves the photo alone for a finger, and for a colour with one photo", () => {
      try {
        vi.useFakeTimers();
        const { container, move, overPhoto } = card();
        move(60, "touch");
        act(() => vi.advanceTimersByTime(HOVER_PHOTO_MS * 2));
        expect(drawn(container)).toEqual([file("0-0")]);

        fireEvent.click(swatch("Đen"));
        overPhoto();
        act(() => vi.advanceTimersByTime(HOVER_PHOTO_MS * 2));
        expect(drawn(container)).toEqual([file("1-0")]);
      } finally {
        vi.useRealTimers();
      }
    });
  });

  it("keeps the whole card as one link, which comes before the controls for the keyboard", () => {
    show({ product: dress });

    const link = screen.getByRole("link", { name: "Linh Lan Dress" });
    expect(screen.getAllByRole("link")).toHaveLength(1);
    expect(link.compareDocumentPosition(swatch("Đen")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("the quick add of the hover bar", () => {
  function card(
    core: ReturnType<typeof fakeCore>,
    product = dress,
    storage = memoryGuestStorage(),
  ) {
    renderApp(
      <>
        <Header categories={[]} showTryOn freeRules={[]} />
        <ProductCard product={product} />
      </>,
      core,
      "vi",
      undefined,
      storage,
    );
    return storage;
  }

  it("lists the sizes of the chosen colour, striking out what is sold out", async () => {
    card(fakeCore({ ...GUEST_ROUTES, ...catalogRoutes }));

    const group = await sizes();
    expect(group.getByRole("button", { name: "S" })).toBeEnabled();
    expect(group.getByRole("button", { name: "L, hết hàng" })).toBeDisabled();
    expect(group.getByRole("button", { name: "L, hết hàng" })).toHaveClass("line-through");

    fireEvent.click(swatch("Đen"));
    expect(group.getByRole("button", { name: "M, hết hàng" })).toBeDisabled();
    expect(group.getByRole("button", { name: "L" })).toBeEnabled();
  });

  it("adds one of the size clicked to a guest's cart and opens the mini-cart", async () => {
    const core = fakeCore({ ...GUEST_ROUTES, ...catalogRoutes });
    const storage = card(core);
    fireEvent.click(swatch("Đen"));

    fireEvent.click((await sizes()).getByRole("button", { name: "S" }));

    expect(await screen.findByText("Đã thêm Linh Lan Dress · Đen · S")).toBeInTheDocument();
    expect(storage.value.lines).toEqual([
      { variant_id: idOf("Đen", "S"), product_slug: "linh-lan-dress", quantity: 1 },
    ]);
    expect(screen.getByRole("dialog", { name: /^Giỏ hàng \(/ })).toBeInTheDocument();
    expect(core.calls.some((call) => call.route.startsWith("PUT"))).toBe(false);
  });

  it("asks for a size when the bag is pressed first, and moves the focus to the sizes", async () => {
    card(fakeCore({ ...GUEST_ROUTES, ...catalogRoutes }));

    fireEvent.click(await bag());

    expect(screen.getByRole("alert")).toHaveTextContent("Bạn chọn size trước nhé.");
    expect((await sizes()).getByRole("button", { name: "S" })).toHaveFocus();
  });

  it("adds a product with one size from the bag button", async () => {
    const storage = card(fakeCore({ ...GUEST_ROUTES, ...catalogRoutes }), productBySlug("kep-bag"));

    fireEvent.click(await bag("Kep Shoulder Bag"));

    expect(await screen.findByText("Đã thêm Kep Shoulder Bag · Kem · Freesize")).toBeInTheDocument();
    expect(storage.value.lines).toHaveLength(1);
  });

  it("shows a refusal by its code and leaves the mini-cart closed", async () => {
    // Two of Kem S are left, and two are in the bag already.
    const storage = memoryGuestStorage({
      lines: [{ variant_id: idOf("Kem", "S"), product_slug: "linh-lan-dress", quantity: 2 }],
      merge_key: null,
    });
    card(fakeCore({ ...GUEST_ROUTES, ...catalogRoutes }), dress, storage);

    fireEvent.click((await sizes()).getByRole("button", { name: "S" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Sản phẩm không đủ số lượng.");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(storage.value.lines[0].quantity).toBe(2);
  });

  it("adds to a Customer's cart through core-api, by the same codes", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      ...catalogRoutes,
      "GET /cart": () => json(200, { items: [], subtotal: 0 }),
      [`PUT /cart/items/${idOf("Kem", "M")}`]: () => json(409, { code: "OUT_OF_STOCK", status: 409 }),
    });
    card(core);
    await screen.findByRole("button", { name: "Giỏ hàng, chưa có sản phẩm" });

    fireEvent.click((await sizes()).getByRole("button", { name: "M" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Sản phẩm không đủ số lượng.");
    expect(core.calls.find((call) => call.route.startsWith("PUT"))).toMatchObject({
      body: { quantity: 1 },
    });
  });

  it("gives Staff the swatches but no way to add", async () => {
    const core = fakeCore({ ...signedInRoutes({ ...CUSTOMER, role: "STAFF" }), ...catalogRoutes });
    card(core);

    await waitFor(() => expect(core.count("GET /me")).toBe(1));
    expect(swatch("Đen")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /^Chọn size/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /vào giỏ$/ })).not.toBeInTheDocument();
    expect(core.calls.some((call) => call.route.includes("/cart"))).toBe(false);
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
