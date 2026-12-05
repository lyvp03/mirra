// Helpers of the staging flows (playwright.staging.config.ts). Nothing is mocked: the flows read
// the real catalog through core-api to choose what to buy, then drive the real screens.
//
// Environment:
//   STAGING_URL                  the origin under test (required by the config)
//   STAGING_API_URL              core-api, default `${STAGING_URL}/api/v1` (B5 1-1: one origin)
//   STAGING_GUEST_EMAIL          where guest orders are confirmed, default e2e-staging@example.com
//   STAGING_CUSTOMER_EMAIL/PASSWORD  a Customer: the chat flow and the try-on consent screen
//   STAGING_TRYON_EMAIL/PASSWORD     optional: a verified Customer who has NOT accepted the photo
//                                    terms yet (default: the Customer above)
//   STAGING_ADMIN_EMAIL/PASSWORD     an Admin: confirms an order
//   STAGING_INSECURE=1           accept a self-signed certificate
// Flows whose account is missing are skipped with the reason. Every order a flow places is
// cancelled at its end, so stock comes back; the chat flow calls the real model (it costs money).
import { expect, type APIRequestContext, type Page } from "@playwright/test";

import vi from "../messages/vi.json";

export { vi };

const origin = (process.env.STAGING_URL ?? "").replace(/\/+$/, "");
export const API = (process.env.STAGING_API_URL ?? `${origin}/api/v1`).replace(/\/+$/, "");
export const GUEST_EMAIL = process.env.STAGING_GUEST_EMAIL ?? "e2e-staging@example.com";
export const PROVINCE = "01"; // Hà Nội, where the warehouse is

export type Account = { email: string; password: string };

/** The account of `prefix`_EMAIL / _PASSWORD, or null when either is missing. */
export function account(prefix: string): Account | null {
  const email = process.env[`${prefix}_EMAIL`];
  const password = process.env[`${prefix}_PASSWORD`];
  return email && password ? { email, password } : null;
}

type Variant = { id: string; color: string; size: string; in_stock: boolean; low_stock: number | null };
type Product = { slug: string; name: string; variants: Variant[] };
export type Choice = { slug: string; name: string; variant: Variant };

/**
 * A product of the list (in its default order) with a variant well in stock: `low_stock` is
 * null above the low-stock threshold (ADR 0016), so buying one never sells it out.
 */
export async function stockedProduct(request: APIRequestContext, query = ""): Promise<Choice> {
  const list = await request.get(`${API}/products?in_stock=true&page_size=40${query}`);
  expect(list.ok(), `GET /products: ${list.status()}`).toBe(true);
  const { items } = (await list.json()) as { items: Product[] };
  for (const card of items) {
    const detail = await request.get(`${API}/products/${encodeURIComponent(card.slug)}`);
    if (!detail.ok()) continue;
    const product = (await detail.json()) as Product;
    const variant = product.variants.find((item) => item.in_stock && item.low_stock === null);
    if (variant) return { slug: product.slug, name: product.name, variant };
  }
  throw new Error(`No product with plenty of stock in ${API}/products`);
}

export async function firstWard(request: APIRequestContext): Promise<string> {
  const res = await request.get(`${API}/provinces/${PROVINCE}/wards`);
  expect(res.ok(), `GET /provinces/${PROVINCE}/wards: ${res.status()}`).toBe(true);
  const { items } = (await res.json()) as { items: { code: string }[] };
  return items[0].code;
}

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** On the product page (S04): the colour, then the size of `choice`. */
export async function chooseVariant(page: Page, choice: Choice) {
  const color = new RegExp(`^${escape(choice.variant.color)}(,|$)`);
  await page.getByRole("radio", { name: color }).first().check({ force: true });
  await page
    .getByRole("group", { name: vi.product.size })
    .getByText(choice.variant.size, { exact: true })
    .click();
}

/** Sign-in (S11), then back to `next`. */
export async function signIn(page: Page, who: Account, next: string) {
  await page.goto(`/login?next=${encodeURIComponent(next)}`);
  await page.getByLabel(vi.auth.fields.email, { exact: true }).fill(who.email);
  await page.getByLabel(vi.auth.fields.password, { exact: true }).fill(who.password);
  await page.getByRole("main").getByRole("button", { name: vi.login.submit }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

export const checkoutForm = (page: Page) => page.getByRole("form", { name: vi.checkout.title });
export const checkoutSummary = (page: Page) => page.getByRole("region", { name: vi.checkout.summary });

/** The guest's contact and address on S07. */
export async function fillGuestForm(page: Page, ward: string) {
  const form = checkoutForm(page);
  const a = vi.addresses;
  await form.getByLabel(vi.checkout.email, { exact: true }).fill(GUEST_EMAIL);
  await form.getByLabel(a.receiver, { exact: true }).fill("Khách Kiểm Thử Staging");
  await form.getByLabel(a.phone, { exact: true }).fill("0912345678");
  await form.getByLabel(a.province, { exact: true }).selectOption(PROVINCE);
  await form.getByLabel(a.ward, { exact: true }).selectOption(ward);
  await form.getByLabel(a.street, { exact: true }).fill("Số 1, đường Kiểm Thử");
}

/** Cancels the order open on the screen (S08, S10 or S18) with "Đổi ý". */
export async function cancelOrderOnScreen(page: Page) {
  const o = vi.orders.cancel;
  await page.getByRole("button", { name: o.action }).click();
  const dialog = page.getByRole("alertdialog", { name: o.title });
  await dialog.getByRole("radio", { name: o.changedMind }).check();
  await dialog.getByRole("button", { name: o.confirm }).click();
  await expect(dialog).toBeHidden();
}
