// Staging: an order paid by VietQR opens S08 with the QR drawn from the payOS link (UC08), then
// is cancelled there (UC10) so the stock comes back. On staging payOS is the fake gateway or a
// real link that simply expires: nothing is paid.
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

test("the VietQR screen shows the QR of a new order", async ({ page, request }) => {
  const choice = await stockedProduct(request);
  const ward = await firstWard(request);

  await page.goto(`/products/${choice.slug}`);
  await chooseVariant(page, choice);
  await page.getByRole("button", { name: vi.product.buyNow }).click();
  await expect(page).toHaveURL("/checkout");
  await fillGuestForm(page, ward);
  await checkoutForm(page).getByRole("radio", { name: /VietQR/ }).check();
  await expect(checkoutSummary(page)).not.toContainText(vi.checkout.unknown);
  await checkoutSummary(page).getByRole("button", { name: vi.checkout.placeOrder }).click();

  await expect(page).toHaveURL(/\/checkout\/payment\/\w+$/, { timeout: 30_000 });
  const code = page.url().split("/").pop()!;
  const qr = page.getByRole("img", { name: `Mã QR chuyển khoản đơn ${code}` });
  await expect(qr).toBeVisible();
  const box = await qr.boundingBox();
  expect(box!.width).toBeGreaterThan(120); // drawn, not a placeholder
  await expect(page.getByText(code, { exact: true }).first()).toBeVisible();
  await expect(page.getByText(/^1[45]:[0-5]\d$/)).toBeVisible(); // the 15-minute countdown

  await cancelOrderOnScreen(page);
  await expect(page.getByText(vi.payment.cancelled)).toBeVisible();
});
