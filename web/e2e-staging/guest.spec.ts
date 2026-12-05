// Staging: a guest browses, opens a product, puts it in the browser's cart and places a COD order
// (UC05, UC06, UC07; S02, S04, S05, S06, S07, S09, S10), then cancels it from the tracking page so
// the stock comes back (UC10).
import { expect, test } from "@playwright/test";

import {
  cancelOrderOnScreen,
  checkoutForm,
  checkoutSummary,
  chooseVariant,
  fillGuestForm,
  firstWard,
  stockedProduct,
  vi,
} from "./staging";

test("a guest browses, adds to the cart and places a COD order", async ({ page, request }) => {
  const choice = await stockedProduct(request);
  const ward = await firstWard(request);

  // The list (S02), then the product found by its name (S03 search) and opened from its card.
  await page.goto("/products");
  await expect(page.getByRole("main").getByRole("article").first()).toBeVisible();
  await page.goto(`/products?q=${encodeURIComponent(choice.name)}`);
  await page.getByRole("main").getByRole("link", { name: choice.name, exact: true }).first().click();
  await expect(page).toHaveURL(new RegExp(`/products/${choice.slug}`));
  await expect(page.getByRole("heading", { level: 1, name: choice.name })).toBeVisible();

  // S04 → S05 mini-cart → S06 cart.
  await chooseVariant(page, choice);
  await page.getByRole("button", { name: vi.product.addToCart }).click();
  const miniCart = page.getByRole("dialog", { name: /^Giỏ hàng \(/ });
  await expect(miniCart).toBeVisible();
  await miniCart.getByRole("link", { name: vi.cart.view }).click();
  await expect(page).toHaveURL("/cart");
  await expect(page.getByRole("main").getByRole("article", { name: choice.name })).toBeVisible();
  await page.getByRole("button", { name: /^Thanh toán \(1\)/ }).click();

  // S07: the fee is known once the ward is chosen; COD is the default.
  await expect(page).toHaveURL("/checkout");
  await expect(checkoutForm(page).getByRole("radio", { name: /COD/ })).toBeChecked();
  await fillGuestForm(page, ward);
  await expect(checkoutSummary(page)).not.toContainText(vi.checkout.unknown);
  await checkoutSummary(page).getByRole("button", { name: vi.checkout.placeOrder }).click();

  // S09, then the tracking page (S10) where the guest cancels.
  await expect(page).toHaveURL(/\/checkout\/success\/\w+$/, { timeout: 30_000 });
  await expect(page.getByRole("heading", { name: vi.orders.placed.title })).toBeVisible();
  await expect(page.getByText(/Thanh toán khi nhận hàng/)).toBeVisible();
  const code = page.url().split("/").pop()!;
  await page.getByRole("link", { name: vi.orders.placed.viewOrder }).click();
  await expect(page).toHaveURL(`/orders/${code}`);
  await expect(page.getByRole("heading", { name: `Đơn #${code}` })).toBeVisible();
  await cancelOrderOnScreen(page);
  await expect(page.getByText(vi.orders.cancel.done)).toBeVisible();
});
