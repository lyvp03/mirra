import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { OrderDetailScreen } from "@/components/admin/order-detail";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.ordersList");
  return { title: `${t("title")} · Mirra` };
}

// Screen A02: the order is named by its id (B5 3-3), the code is shown once it is read.
export default async function AdminOrderPage({ params }: PageProps<"/admin/orders/[id]">) {
  const { id } = await params;
  return <OrderDetailScreen id={id} />;
}
