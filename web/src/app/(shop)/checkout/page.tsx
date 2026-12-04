import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CheckoutScreen } from "@/components/checkout/checkout-screen";
import { getSettingsOrUnknown } from "@/lib/catalog/server";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("checkout");
  return { title: `${t("title")} · Mirra` };
}

// Screen S07 and M-Checkout. The lines come from the cart, which lives in the browser or behind
// the session (B5 2-1 point 5): everything is read there. The settings give the VietQR deadline.
export default async function CheckoutPage() {
  const settings = await getSettingsOrUnknown();
  return <CheckoutScreen paymentTimeoutMinutes={settings.paymentTimeoutMinutes} />;
}
