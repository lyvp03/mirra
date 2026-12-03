// WPAC-04, WPAC-05: adding on S04, the header's cart and mini-cart (S05), the cart screen (S06),
// for a guest (the browser's cart priced from the catalog) and a Customer (core-api's cart), and
// the merge after a sign-in.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Header } from "@/components/shop/header";
import { ProductView } from "@/components/shop/product-view";
import { memoryGuestStorage, type GuestCart } from "@/lib/cart/guest";
import type { Cart, CartLine } from "@/lib/cart/schemas";
import { productBySlug } from "@/test/catalog";
import {
  CUSTOMER,
  fakeCore,
  GUEST_ROUTES,
  json,
  problem,
  signedInRoutes,
  type Call,
} from "@/test/core";
import { renderApp } from "@/test/render";

import { CartScreen } from "./cart-screen";

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const RULES = [
  { minSubtotal: 499_000, maxKm: 30 },
  { minSubtotal: 799_000, maxKm: null },
];
const dress = productBySlug("linh-lan-dress");
const blouse = productBySlug("suong-blouse");
const idOf = (product: typeof dress, color: string, size: string) =>
  product.variants.find((item) => item.color === color && item.size === size)!.id;
const KEM_S = idOf(dress, "Kem", "S"); // 2 left
const KEM_M = idOf(dress, "Kem", "M");
const DEN_S = idOf(dress, "Đen", "S");
const BLOUSE_M = idOf(blouse, "Kem", "M");

const catalogRoutes = {
  "GET /products/linh-lan-dress": () => json(200, dress),
  "GET /products/suong-blouse": () => json(200, blouse),
};

const serverLine = (change: Partial<CartLine> = {}): CartLine => ({
  variant_id: KEM_M,
  product_id: dress.id,
  product_slug: "linh-lan-dress",
  product_name: "Linh Lan Dress",
  color: "Kem",
  size: "M",
  quantity: 1,
  unit_price: 995_000,
  original_price: 995_000,
  thumbnail_url: "http://media.test/linh-lan-dress/0-0.svg",
  in_stock: true,
  available: null,
  purchasable: true,
  ...change,
});
const cartOf = (...items: CartLine[]): Cart => ({
  items,
  subtotal: items
    .filter((line) => line.purchasable)
    .reduce((sum, line) => sum + (line.unit_price ?? 0) * line.quantity, 0),
});

const guestCart = (...lines: [string, number, string?][]): GuestCart => ({
  lines: lines.map(([variant_id, quantity, product_slug = "linh-lan-dress"]) => ({
    variant_id,
    product_slug,
    quantity,
  })),
  merge_key: null,
});

function productPage(core: ReturnType<typeof fakeCore>, storage = memoryGuestStorage()) {
  const view = renderApp(
    <>
      <Header categories={[]} showTryOn freeRules={RULES} />
      <ProductView product={dress} breadcrumb={<nav aria-label="crumbs" />} freeRules={RULES} />
    </>,
    core,
    "vi",
    undefined,
    storage,
  );
  return { ...view, storage };
}

const pickSize = (name: string) =>
  fireEvent.click(
    within(screen.getByRole("group", { name: "Kích thước" })).getByRole("radio", { name }),
  );
const addButton = () => screen.findByRole("button", { name: "Thêm vào giỏ" });
const miniCart = () => within(screen.getByRole("dialog", { name: /^Giỏ hàng \(/ }));

describe("adding on the product page (S04) and the mini-cart (S05)", () => {
  it("adds a guest's choice to the browser's cart and shows it in the mini-cart", async () => {
    const core = fakeCore({ ...GUEST_ROUTES, ...catalogRoutes });
    const { storage } = productPage(core);

    pickSize("M");
    fireEvent.click(
      within(await screen.findByRole("group", { name: "Số lượng" })).getByRole("button", {
        name: "Tăng số lượng",
      }),
    );
    fireEvent.click(await addButton());

    expect(await screen.findByText("Đã thêm Linh Lan Dress · Kem · M")).toBeInTheDocument();
    expect(storage.value.lines).toEqual([
      { variant_id: KEM_M, product_slug: "linh-lan-dress", quantity: 2 },
    ]);
    const lines = await miniCart().findByRole("list", { name: "Sản phẩm trong giỏ" });
    expect(within(lines).getByText("Màu: Kem · Size: M")).toBeInTheDocument();
    expect(miniCart().getByText("Tạm tính (2 sản phẩm)")).toBeInTheDocument();
    expect(miniCart().getByText("1.990.000đ")).toBeInTheDocument();
    // 1.990.000đ passes the rule at any distance.
    expect(miniCart().getByText("miễn phí giao hàng").parentElement).toHaveTextContent(
      "Đơn của bạn được miễn phí giao hàng (từ 799K, mọi khoảng cách)",
    );
    expect(miniCart().getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
    expect(miniCart().getByRole("link", { name: "Xem giỏ hàng" })).toHaveAttribute("href", "/cart");
    expect(miniCart().queryByRole("button", { name: /Thanh toán/ })).not.toBeInTheDocument();
    expect(core.calls.some((call) => call.route.startsWith("PUT"))).toBe(false);
  });

  it("asks for a size before adding", async () => {
    productPage(fakeCore({ ...GUEST_ROUTES, ...catalogRoutes }));

    fireEvent.click(await addButton());

    expect(screen.getByRole("alert")).toHaveTextContent("Bạn chọn size trước nhé.");
  });

  it("refuses more than the stock, by code", async () => {
    productPage(fakeCore({ ...GUEST_ROUTES, ...catalogRoutes }));
    pickSize("S"); // 2 left
    const plus = within(await screen.findByRole("group", { name: "Số lượng" })).getByRole(
      "button",
      { name: "Tăng số lượng" },
    );
    fireEvent.click(plus);
    fireEvent.click(plus);

    fireEvent.click(await addButton());

    expect(await screen.findByText("Sản phẩm không đủ số lượng.")).toBeInTheDocument();
  });

  it("adds to a Customer's line with PUT, summing what is there", async () => {
    let cart = cartOf(serverLine({ quantity: 2 }));
    const core = fakeCore({
      ...signedInRoutes(),
      ...catalogRoutes,
      "GET /cart": () => json(200, cart),
      [`PUT /cart/items/${KEM_M}`]: (call: Call) => {
        cart = cartOf(serverLine({ quantity: (call.body as { quantity: number }).quantity }));
        return json(200, cart);
      },
    });
    productPage(core);
    // The header's count, once the cart is read.
    expect(await screen.findByRole("button", { name: "Giỏ hàng, 1 sản phẩm" })).toBeInTheDocument();

    pickSize("M");
    fireEvent.click(await addButton());

    await screen.findByText("Đã thêm Linh Lan Dress · Kem · M");
    expect(core.calls.find((call) => call.route.startsWith("PUT"))).toMatchObject({
      token: "token-1",
      body: { quantity: 3 },
    });
  });

  it("shows the cap of 10 and sends nothing", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      ...catalogRoutes,
      "GET /cart": () => json(200, cartOf(serverLine({ quantity: 10 }))),
    });
    productPage(core);
    await screen.findByRole("button", { name: "Giỏ hàng, 1 sản phẩm" });

    pickSize("M");
    fireEvent.click(await addButton());

    expect(
      await screen.findByText(
        "Giỏ đã có 10 chiếc mẫu này (màu, size đã chọn). Mỗi sản phẩm tối đa 10 chiếc trong giỏ.",
      ),
    ).toBeInTheDocument();
    expect(core.calls.some((call) => call.route.startsWith("PUT"))).toBe(false);
  });

  it("shows core-api's refusal by code", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      ...catalogRoutes,
      "GET /cart": () => json(200, cartOf()),
      [`PUT /cart/items/${KEM_M}`]: () => problem(409, "OUT_OF_STOCK"),
    });
    productPage(core);
    await screen.findByRole("button", { name: "Giỏ hàng, chưa có sản phẩm" });

    pickSize("M");
    fireEvent.click(await addButton());

    expect(await screen.findByText("Sản phẩm không đủ số lượng.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("gives Staff no cart and no way to add", async () => {
    const core = fakeCore({ ...signedInRoutes({ ...CUSTOMER, role: "STAFF" }), ...catalogRoutes });
    productPage(core);

    await waitFor(() => expect(core.count("GET /me")).toBe(1));
    expect(screen.queryByRole("button", { name: /^Giỏ hàng/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Thêm vào giỏ" })).not.toBeInTheDocument();
    expect(core.calls.some((call) => call.route.includes("/cart"))).toBe(false);
  });
});

function cartScreen(core: ReturnType<typeof fakeCore>, storage = memoryGuestStorage()) {
  const view = renderApp(<CartScreen freeRules={RULES} />, core, "vi", undefined, storage);
  return { ...view, storage };
}

const line = (name: string) => screen.getByRole("article", { name });

describe("the cart screen (S06)", () => {
  it("shows a guest's lines priced now, chosen for checkout, with the warnings", async () => {
    const storage = memoryGuestStorage(
      guestCart([KEM_S, 3], [BLOUSE_M, 1, "suong-blouse"], ["gone-variant", 1]),
    );
    cartScreen(fakeCore({ ...GUEST_ROUTES, ...catalogRoutes }), storage);

    expect(await screen.findByRole("heading", { name: "Giỏ hàng (2)" })).toBeInTheDocument();
    expect(
      within(line("Linh Lan Dress")).getByText(
        "Chỉ còn 2 sản phẩm Kem · S — giảm số lượng để đặt hàng",
      ),
    ).toBeInTheDocument();
    // The line above the stock cannot be chosen, nor raised.
    expect(within(line("Linh Lan Dress")).getByRole("checkbox")).toBeDisabled();
    expect(
      within(line("Linh Lan Dress")).getByRole("button", { name: "Tăng số lượng" }),
    ).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "Chọn tất cả (1/2)" })).toBeChecked();
    const summary = within(screen.getByRole("region", { name: "Tóm tắt đơn" }));
    expect(summary.getByText("Tạm tính (1 sản phẩm)")).toBeInTheDocument();
    expect(summary.getAllByText("445.000đ")).not.toHaveLength(0);
    expect(summary.getByText(/Đăng nhập/)).toBeInTheDocument();
    // The chosen line goes to checkout (C5).
    expect(summary.getByRole("button", { name: "Thanh toán (1)" })).toBeEnabled();
    // The variant that no longer exists was dropped from the browser.
    await waitFor(() => expect(storage.value.lines).toHaveLength(2));
  });

  it("changes a guest's quantity, variant and lines in the browser", async () => {
    const storage = memoryGuestStorage(guestCart([KEM_M, 1], [BLOUSE_M, 1, "suong-blouse"]));
    cartScreen(fakeCore({ ...GUEST_ROUTES, ...catalogRoutes }), storage);
    await screen.findByRole("heading", { name: "Giỏ hàng (2)" });

    fireEvent.click(within(line("Linh Lan Dress")).getByRole("button", { name: "Tăng số lượng" }));
    await waitFor(() => expect(storage.value.lines[0].quantity).toBe(2));

    const select = await within(line("Linh Lan Dress")).findByRole("combobox", {
      name: "Màu và size của Linh Lan Dress",
    });
    fireEvent.change(select, { target: { value: DEN_S } });
    await waitFor(() =>
      expect(storage.value.lines.map((item) => item.variant_id)).toEqual([BLOUSE_M, DEN_S]),
    );

    fireEvent.click(screen.getByRole("button", { name: "Xóa Suong Blouse khỏi giỏ" }));
    await waitFor(() => expect(storage.value.lines).toHaveLength(1));
  });

  it("changes a Customer's cart through core-api", async () => {
    let cart = cartOf(
      serverLine(),
      serverLine({
        variant_id: BLOUSE_M,
        product_slug: "suong-blouse",
        product_name: "Suong Blouse",
        unit_price: null,
        purchasable: false,
      }),
    );
    const core = fakeCore({
      ...signedInRoutes(),
      ...catalogRoutes,
      "GET /cart": () => json(200, cart),
      [`PUT /cart/items/${KEM_M}`]: (call: Call) => {
        cart = cartOf(
          serverLine({ quantity: (call.body as { quantity: number }).quantity }),
          cart.items[1],
        );
        return json(200, cart);
      },
      [`DELETE /cart/items/${BLOUSE_M}`]: () => {
        cart = cartOf(cart.items[0]);
        return json(200, cart);
      },
      [`DELETE /cart/items/${KEM_M}`]: () => {
        cart = cartOf();
        return json(200, cart);
      },
    });
    cartScreen(core);
    await screen.findByRole("heading", { name: "Giỏ hàng (2)" });

    // A line no longer sold can only be removed.
    const notSold = line("Suong Blouse");
    expect(within(notSold).getByText("Sản phẩm hiện không bán. Bạn xóa khỏi giỏ nhé.")).toBeVisible();
    expect(within(notSold).queryByRole("group")).not.toBeInTheDocument();

    fireEvent.click(within(line("Linh Lan Dress")).getByRole("button", { name: "Tăng số lượng" }));
    await waitFor(() =>
      expect(core.calls.find((call) => call.route.startsWith("PUT"))?.body).toEqual({ quantity: 2 }),
    );

    fireEvent.click(within(notSold).getByRole("button", { name: "Xóa Suong Blouse khỏi giỏ" }));
    expect(await screen.findByRole("heading", { name: "Giỏ hàng (1)" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Xóa đã chọn" }));
    expect(await screen.findByText("Giỏ hàng đang trống")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Xem sản phẩm mới" })).toHaveAttribute(
      "href",
      "/products",
    );
  });

  describe("the summary bar on a phone", () => {
    /** A window `width` px wide, for the media query of the bar. */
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

    it("tells the page its height on a phone, so the chat button stands clear of the amount", async () => {
      windowOf(390);
      vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(72);
      const storage = memoryGuestStorage(guestCart([KEM_M, 2]));
      const { unmount } = cartScreen(fakeCore({ ...GUEST_ROUTES, ...catalogRoutes }), storage);
      await screen.findByRole("heading", { name: "Giỏ hàng (1)" });

      await waitFor(() =>
        expect(document.documentElement.style.getPropertyValue("--bottom-bar")).toBe("72px"),
      );
      expect(screen.getByRole("region", { name: "Tóm tắt đơn" })).toHaveClass("max-md:fixed");

      unmount();
      expect(document.documentElement.style.getPropertyValue("--bottom-bar")).toBe("");
    });

    it("says nothing on a wider screen, where the summary is in the page", async () => {
      windowOf(1024);
      const storage = memoryGuestStorage(guestCart([KEM_M, 2]));
      cartScreen(fakeCore({ ...GUEST_ROUTES, ...catalogRoutes }), storage);
      await screen.findByRole("heading", { name: "Giỏ hàng (1)" });

      expect(document.documentElement.style.getPropertyValue("--bottom-bar")).toBe("");
    });
  });

  it("tells Staff the cart is for customers, asking nothing", async () => {
    const core = fakeCore(signedInRoutes({ ...CUSTOMER, role: "ADMIN" }));
    cartScreen(core);

    expect(
      await screen.findByText("Giỏ hàng chỉ dành cho tài khoản khách hàng."),
    ).toBeInTheDocument();
    expect(core.calls.some((call) => call.route.includes("/cart"))).toBe(false);
  });
});

describe("the merge after a sign-in (UC06.3)", () => {
  it("sends the browser's lines once with a key, empties them and reports what was left out", async () => {
    const storage = memoryGuestStorage(guestCart([KEM_M, 2], ["hidden-variant", 1]));
    const core = fakeCore({
      ...signedInRoutes(),
      ...catalogRoutes,
      "POST /cart/merge": () =>
        json(200, {
          ...cartOf(serverLine({ quantity: 2 })),
          skipped: [{ variant_id: "hidden-variant", reason: "PRODUCT_UNAVAILABLE" }],
        }),
      "GET /cart": () => json(200, cartOf(serverLine({ quantity: 2 }))),
    });
    cartScreen(core, storage);

    expect(
      await screen.findByText(
        "1 sản phẩm trong giỏ trước khi đăng nhập không còn bán nên đã được bỏ ra.",
      ),
    ).toBeInTheDocument();
    expect(core.count("POST /cart/merge")).toBe(1);
    const merge = core.calls.find((call) => call.route === "POST /cart/merge")!;
    expect(merge.body).toEqual({
      lines: [
        { variant_id: KEM_M, quantity: 2 },
        { variant_id: "hidden-variant", quantity: 1 },
      ],
    });
    expect((merge.init.headers as Record<string, string>)["Idempotency-Key"]).toMatch(/\S/);
    expect(storage.value.lines).toEqual([]);
    expect(await screen.findByRole("heading", { name: "Giỏ hàng (1)" })).toBeInTheDocument();
  });

  it("keeps the lines and the key when the merge fails", async () => {
    const storage = memoryGuestStorage(guestCart([KEM_M, 2]));
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /cart/merge": () => problem(500, "INTERNAL_ERROR"),
      "GET /cart": () => json(200, cartOf()),
    });
    cartScreen(core, storage);

    expect(await screen.findByText("Giỏ hàng đang trống")).toBeInTheDocument();
    expect(storage.value.lines).toHaveLength(1);
    expect(storage.value.merge_key).toMatch(/\S/);
  });

  it("tries a failed merge again when the cart screen opens", async () => {
    const storage = memoryGuestStorage(guestCart([KEM_M, 2]));
    let fail = true;
    const core = fakeCore({
      ...signedInRoutes(),
      ...catalogRoutes,
      "POST /cart/merge": () =>
        fail
          ? problem(503, "INTERNAL_ERROR")
          : json(200, { ...cartOf(serverLine({ quantity: 2 })), skipped: [] }),
      "GET /cart": () => json(200, cartOf()),
    });
    function Shop() {
      const [open, setOpen] = useState(false);
      return open ? (
        <CartScreen freeRules={RULES} />
      ) : (
        <button type="button" onClick={() => setOpen(true)}>
          open the cart
        </button>
      );
    }
    renderApp(<Shop />, core, "vi", undefined, storage);
    await waitFor(() => expect(core.count("POST /cart/merge")).toBe(1));
    await waitFor(() => expect(storage.value.merge_key).toMatch(/\S/));
    fail = false;

    fireEvent.click(screen.getByRole("button", { name: "open the cart" }));

    expect(await screen.findByRole("heading", { name: "Giỏ hàng (1)" })).toBeInTheDocument();
    expect(core.count("POST /cart/merge")).toBe(2);
    expect(storage.value.lines).toEqual([]);
  });

  it("leaves a staff member's browser cart alone", async () => {
    const storage = memoryGuestStorage(guestCart([KEM_M, 2]));
    const core = fakeCore(signedInRoutes({ ...CUSTOMER, role: "STAFF" }));
    cartScreen(core, storage);

    await screen.findByText("Giỏ hàng chỉ dành cho tài khoản khách hàng.");
    expect(core.count("POST /cart/merge")).toBe(0);
    expect(storage.value.lines).toHaveLength(1);
  });
});
