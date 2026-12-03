import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { OrderPlaced } from "@/components/orders/order-placed";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("orders.placed");
  return { title: `${t("title")} · Mirra` };
}

// Screen S09: the answer of the placed order was kept in the browser.
export default async function OrderPlacedPage({ params }: PageProps<"/checkout/success/[code]">) {
  const { code } = await params;
  return <OrderPlaced code={code} />;
}
