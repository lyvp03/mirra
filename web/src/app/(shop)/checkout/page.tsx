import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CheckoutScreen } from "@/components/checkout/checkout-screen";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("checkout");
  return { title: `${t("title")} · Mirra` };
}

// Screen S07 and M-Checkout. The lines come from the cart, which lives in the browser or behind
// the session (B5 2-1 point 5): everything is read there.
export default function CheckoutPage() {
  return <CheckoutScreen />;
}
