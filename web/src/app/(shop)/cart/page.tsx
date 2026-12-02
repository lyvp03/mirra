import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CartScreen } from "@/components/cart/cart-screen";
import { getSettingsOrUnknown } from "@/lib/catalog/server";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("cart");
  return { title: `${t("heading")} · Mirra` };
}

// Screen S06 and M-Cart. The cart itself is private, or in the browser: it is read there
// (B5 2-1 point 5); the server gives only the public free-delivery rules.
export default async function CartPage() {
  const settings = await getSettingsOrUnknown();
  return <CartScreen freeRules={settings.freeRules} />;
}
