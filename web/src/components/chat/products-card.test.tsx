// WAOC-02: the prices on a product card of the chat (B7 4-3, mockup S24).
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { productsCardSchema, type ProductCardItem } from "@/lib/chat/schemas";
import { fakeCore, GUEST_ROUTES } from "@/test/core";
import { renderApp } from "@/test/render";

import { ProductsCardView } from "./products-card";

const item = (change: Partial<ProductCardItem> = {}): ProductCardItem => ({
  product_id: "p",
  slug: "may-silk-dress",
  name: "May Silk Dress",
  thumbnail_url: "",
  price: 649_000,
  sale_price: null,
  in_stock: true,
  try_on_enabled: false,
  ...change,
});

/** The entries of the card, one per product. */
function show(...items: ProductCardItem[]): HTMLElement[] {
  renderApp(
    <ProductsCardView card={{ type: "products", items, action: "view" }} onLeave={() => {}} />,
    fakeCore(GUEST_ROUTES),
  );
  return screen.getAllByRole("listitem");
}

describe("the prices of a chat product card", () => {
  it("strikes the price before the promotion through, like the list's cards", () => {
    const [entry] = show(item({ sale_price: 649_000, original_price: 945_000 }));
    const sale = within(entry);

    expect(sale.getByText("649.000đ").closest(".text-sale")).not.toBeNull();
    expect(sale.getByText("945.000đ").tagName).toBe("S");
    expect(sale.getByText(/Giá khuyến mãi/)).toHaveClass("sr-only");
    expect(sale.getByText(/Giá gốc/)).toHaveClass("sr-only");
  });

  it("shows one price when the card says nothing of an earlier one, or one not higher", () => {
    const [plain, older, same] = show(
      item({ price: 995_000 }),
      // Sent by an ai-service from before the field: the sale price alone, as before.
      item({ sale_price: 649_000 }),
      item({ sale_price: 649_000, original_price: 649_000 }),
    );

    expect(within(plain).getByText("995.000đ")).toBeInTheDocument();
    expect(within(plain).queryByText(/Giá khuyến mãi/)).not.toBeInTheDocument();
    for (const entry of [older, same]) {
      expect(entry.querySelector(".text-sale")).toHaveTextContent(/^Giá khuyến mãi 649\.000đ$/);
      expect(entry.querySelector("s")).toBeNull();
    }
  });

  it("takes the earlier price as optional data, a whole number of dong", () => {
    const card = (extra: object) => ({ type: "products", items: [{ ...item(), ...extra }] });
    const parsed = (extra: object) => productsCardSchema.parse(card(extra)).items[0];

    expect(parsed({}).original_price).toBeUndefined();
    expect(parsed({ original_price: null }).original_price).toBeNull();
    expect(parsed({ original_price: 945_000 }).original_price).toBe(945_000);
    expect(() => parsed({ original_price: 9.5 })).toThrow();
  });
});
