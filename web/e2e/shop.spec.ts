// WF-04: the shop opens on desktop and mobile, in both languages.
import { expect, test } from "@playwright/test";

import en from "../messages/en.json";
import vi from "../messages/vi.json";
import { collectErrors, mockCore, sidewaysOverflow } from "./core-mock";

test.beforeEach(async ({ page }) => {
  await mockCore(page); // a guest
});

test("the home page opens in Vietnamese without errors or sideways scrolling", async ({ page }) => {
  const problems = collectErrors(page);

  await page.goto("/");

  await expect(page.locator("html")).toHaveAttribute("lang", "vi");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(vi.home.hero.title);
  await expect(page.getByRole("link", { name: vi.account.signIn })).toBeVisible();
  // The threshold is the first free-shipping rule of the shop's settings.
  const { delivery, returns, tryOn } = vi.shop.promo;
  // Running text on every width: the line is there twice, the second copy hidden from readers.
  for (const item of [delivery, "Freeship đơn từ 499K trong 30 km", returns, tryOn]) {
    await expect(page.getByText(item, { exact: true })).toHaveCount(2);
    await expect(page.getByText(item, { exact: true }).first()).toBeVisible();
  }
  await expect(page.getByRole("contentinfo")).toContainText(vi.shop.warehouse);
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(problems).toEqual([]);
});

test("the logo uses the bold script font", async ({ page }) => {
  await page.goto("/");

  const logo = page.getByRole("banner").getByRole("link", { name: "Mirra" });

  await expect(logo).toHaveCSS("font-weight", "700");
  await expect(logo).toHaveCSS("font-family", /Dancing/);
});

test("the language chosen in the footer is kept", async ({ page }) => {
  await page.goto("/");

  await page.getByRole("contentinfo").getByRole("button", { name: "English" }).click();

  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("link", { name: en.home.hero.action })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("link", { name: en.home.hero.action })).toBeVisible();
});

test("an unknown address shows the not found screen", async ({ page }) => {
  const response = await page.goto("/khong-co-trang-nay");

  expect(response?.status()).toBe(404);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(vi.notFound.title);
  await page.getByRole("link", { name: vi.notFound.home }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(vi.home.hero.title);
});
