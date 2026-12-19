import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { OrdersTable } from "@/components/admin/orders-table";
import { isoDate, pageNumber, text } from "@/lib/admin/params";
import { orderStatusSchema, paymentMethodSchema, paymentStatusSchema } from "@/lib/orders/schemas";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.ordersList");
  return { title: `${t("title")} · Mirra` };
}

// Screen A01. The tab, the filters, the search and the page are in the address, so they survive a reload and
// the back button; the list itself is read in the browser (B5 2-1 point 5).
export default async function AdminOrdersPage({ searchParams }: PageProps<"/admin/orders">) {
  const { status, payment_status, payment_method, from, to, q, page } = await searchParams;
  return (
    <OrdersTable
      filter={{
        status: orderStatusSchema.safeParse(status).data,
        paymentStatus: paymentStatusSchema.safeParse(payment_status).data,
        paymentMethod: paymentMethodSchema.safeParse(payment_method).data,
        from: isoDate(from),
        to: isoDate(to),
        q: text(q),
        page: pageNumber(page),
      }}
    />
  );
}
