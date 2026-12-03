import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { OrderList } from "@/components/orders/order-list";
import { orderStatusSchema } from "@/lib/orders/schemas";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("orders");
  return { title: `${t("title")} · Mirra` };
}

// Screen S17. The tab and the page are in the address, so they survive a reload and the back
// button; the list itself is read in the browser (B5 2-1 point 5).
export default async function OrdersPage({ searchParams }: PageProps<"/account/orders">) {
  const { status, page } = await searchParams;
  const wanted = orderStatusSchema.safeParse(status).data;
  const number = typeof page === "string" ? Number.parseInt(page, 10) : 1;
  return <OrderList status={wanted} page={Number.isInteger(number) && number > 0 ? number : 1} />;
}
