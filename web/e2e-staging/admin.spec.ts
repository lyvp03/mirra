// Staging: an Admin confirms a waiting COD order (UC20; A01, A02), then cancels it with a reason
// (UC23) so the stock comes back. The order is placed by the API as a guest just before. Needs
// STAGING_ADMIN_EMAIL and STAGING_ADMIN_PASSWORD. The back office is desktop only (B8).
import { randomUUID } from "node:crypto";

import { expect, test } from "@playwright/test";

import { account, API, firstWard, GUEST_EMAIL, signIn, stockedProduct, vi } from "./staging";

const admin = account("STAGING_ADMIN");
const t = vi.admin;

test("an Admin confirms a waiting order", async ({ page, request, isMobile }) => {
  test.skip(isMobile, "The back office is desktop only (B8)");
  test.skip(!admin, "STAGING_ADMIN_EMAIL and STAGING_ADMIN_PASSWORD are not set");

  // A guest's COD order, as the checkout places it (B5 5-1).
  const choice = await stockedProduct(request);
  const ward = await firstWard(request);
  const lines = [{ variant_id: choice.variant.id, quantity: 1 }];
  const quote = await request.post(`${API}/checkout/quote`, { data: { lines, ward_code: ward } });
  expect(quote.ok(), `quote: ${quote.status()}`).toBe(true);
  const { total } = (await quote.json()) as { total: number };
  const placed = await request.post(`${API}/orders`, {
    headers: { "Idempotency-Key": randomUUID() },
    data: {
      lines,
      address: {
        receiver_name: "Khách Kiểm Thử Staging",
        receiver_phone: "0912345678",
        ward_code: ward,
        street: "Số 1, đường Kiểm Thử",
      },
      guest_email: GUEST_EMAIL,
      payment_method: "COD",
      expected_total: total,
    },
  });
  expect(placed.status(), await placed.text()).toBe(201);
  const { order } = (await placed.json()) as { order: { id: string; code: string; status: string } };
  expect(order.status).toBe("AWAITING_CONFIRMATION");

  await signIn(page, admin!, `/admin/orders/${order.id}`);
  await expect(page).toHaveURL(`/admin/orders/${order.id}`);
  await expect(page.getByRole("heading", { name: `Đơn #${order.code}` })).toBeVisible();
  await expect(page.getByText("Chờ xác nhận").first()).toBeVisible();

  // A guest's COD order: the phone call is ticked first (confirm dialog).
  await page.getByRole("button", { name: t.actions.confirm }).click();
  const confirm = page.getByRole("dialog", { name: `Xác nhận đơn #${order.code}` });
  await confirm.getByRole("checkbox", { name: t.confirmDialog.check }).check();
  await confirm.getByRole("button", { name: t.confirmDialog.submit }).click();
  await expect(page.getByText(t.order.updated)).toBeVisible();
  await expect(page.getByText("Đã xác nhận").first()).toBeVisible();
  await expect(page.getByRole("button", { name: t.actions.confirm })).toHaveCount(0);

  // Put the stock back: a confirmed, unpaid COD order cancelled by the Admin.
  await page.getByRole("button", { name: t.actions.cancel }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("radio", { name: t.cancelDialog.customerAsked }).click();
  await dialog.getByRole("button", { name: t.cancelDialog.submit }).click();
  await expect(page.getByText(t.order.noActions)).toBeVisible();
});
