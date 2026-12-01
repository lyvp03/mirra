// WF-04: the shop opens on desktop and mobile, in both languages.
import { expect, test } from "@playwright/test";

import en from "../messages/en.json";
import vi from "../messages/vi.json";

test("the home page opens in Vietnamese without errors or sideways scrolling", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") problems.push(message.text());
  });
  page.on("pageerror", (error) => problems.push(error.message));

  await page.goto("/");

  await expect(page.locator("html")).toHaveAttribute("lang", "vi");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(vi.home.title);
  await expect(page.getByText(vi.shop.promo)).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  expect(problems).toEqual([]);
});

test("the chosen language is kept", async ({ page }) => {
  await page.goto("/");

  await page.getByRole("button", { name: "English" }).click();

  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByText(en.home.intro)).toBeVisible();
  await page.reload();
  await expect(page.getByText(en.home.intro)).toBeVisible();
});

test("an unknown address shows the not found screen", async ({ page }) => {
  const response = await page.goto("/khong-co-trang-nay");

  expect(response?.status()).toBe(404);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(vi.notFound.title);
  await page.getByRole("link", { name: vi.notFound.home }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(vi.home.title);
});
