// Staging: a Customer signs in, asks the assistant to put a product in the cart, confirms the card
// (UC15, UC16; S24, M-Chat) and finds the line in the cart (S06), then removes it. The real chat
// model answers: each run of this file costs a few chat turns. Needs STAGING_CUSTOMER_EMAIL and
// STAGING_CUSTOMER_PASSWORD.
import { expect, test } from "@playwright/test";

import { account, signIn, stockedProduct, vi } from "./staging";

const customer = account("STAGING_CUSTOMER");

test("a Customer has the assistant add to the cart after confirming", async ({ page, request }) => {
  test.skip(!customer, "STAGING_CUSTOMER_EMAIL and STAGING_CUSTOMER_PASSWORD are not set");
  test.slow(); // a real model, and a tool call or two before the card
  const choice = await stockedProduct(request);

  await signIn(page, customer!, "/");
  await page.getByRole("button", { name: vi.chat.launch, exact: true }).click();
  const chat = page.getByRole("dialog", { name: vi.chat.title });
  const field = chat.getByRole("textbox", { name: vi.chat.field });
  await expect(field).toBeEnabled();

  const { color, size } = choice.variant;
  await field.fill(`Thêm 1 ${choice.name} màu ${color} size ${size} vào giỏ hàng giúp mình.`);
  await field.press("Enter");

  const card = chat.getByRole("region", { name: vi.chat.action.title });
  await expect(card).toBeVisible({ timeout: 90_000 });
  await expect(card).toContainText(choice.name);
  await card.getByRole("button", { name: vi.chat.action.confirm }).click();
  await expect(card.getByText(vi.chat.action.confirmed)).toBeVisible({ timeout: 60_000 });

  await page.goto("/cart");
  const line = page.getByRole("main").getByRole("article", { name: choice.name });
  await expect(line).toBeVisible();
  await expect(line).toContainText(size);
  await line.getByRole("button", { name: `Xóa ${choice.name} khỏi giỏ` }).click();
  await expect(line).toBeHidden();
});
