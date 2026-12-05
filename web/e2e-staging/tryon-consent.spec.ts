// Staging: the photo-terms screen (S20; UC12, BR on consent) opens before the first photo
// try-on, cannot be passed without ticking the box, and can be put off. Nothing is accepted, so
// the account keeps showing it. Needs a verified Customer who has not accepted the current terms:
// STAGING_TRYON_EMAIL/PASSWORD, or else STAGING_CUSTOMER_EMAIL/PASSWORD.
import { expect, test } from "@playwright/test";

import { account, signIn, stockedProduct, vi } from "./staging";

const who = account("STAGING_TRYON") ?? account("STAGING_CUSTOMER");
const t = vi.tryon;

test("the try-on consent screen asks before the first photo", async ({ page, request }) => {
  test.skip(!who, "STAGING_TRYON_* or STAGING_CUSTOMER_* e-mail and password are not set");
  const choice = await stockedProduct(request, "&try_on=true");

  await signIn(page, who!, `/products/${choice.slug}`);
  await expect(page).toHaveURL(new RegExp(`/products/${choice.slug}`));
  const entry = page.getByRole("region", { name: t.entry.title });
  await expect(entry).toBeVisible();
  const start = entry.getByRole("button", { name: t.entry.photo });
  await expect(start).toBeVisible();
  test.skip(
    await entry.getByText(t.entry.unverified).isVisible(),
    "The account's e-mail is not verified: try-on is closed to it",
  );
  await start.click();

  const consent = page.getByRole("dialog", { name: t.consent.title });
  const photoBox = page.getByRole("dialog", { name: t.box.photoTitle });
  await expect(consent.or(photoBox)).toBeVisible();
  test.skip(
    await photoBox.isVisible(),
    "This account already accepted the photo terms; give STAGING_TRYON_* a fresh verified one",
  );

  await expect(consent.getByText(/Điều khoản phiên bản/)).toBeVisible();
  await consent.getByRole("button", { name: t.consent.accept }).click();
  await expect(consent.getByText(t.consent.required)).toBeVisible();
  await expect(consent.getByRole("checkbox", { name: t.consent.check })).not.toBeChecked();

  await consent.getByRole("button", { name: t.consent.later }).click();
  await expect(consent).toBeHidden();
  await expect(photoBox).toBeHidden();
});
