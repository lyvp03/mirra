import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { OrderScreen } from "@/components/orders/order-screen";

export async function generateMetadata({
  params,
}: PageProps<"/account/orders/[code]">): Promise<Metadata> {
  const t = await getTranslations("orders");
  return { title: `${t("code", { code: (await params).code })} · Mirra` };
}

// Screen S18.
export default async function OrderPage({ params }: PageProps<"/account/orders/[code]">) {
  const { code } = await params;
  return <OrderScreen code={code} />;
}
