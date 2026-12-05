import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { CustomerDetailScreen } from "@/components/admin/customers";
import { isUuid } from "@/lib/admin/params";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.customers");
  return { title: `${t("detailTitle")} · Mirra` };
}

// A08, one customer (UC24.1): her account, her orders, the lock.
export default async function CustomerPage({ params }: PageProps<"/admin/customers/[id]">) {
  const { id } = await params;
  if (!isUuid(id)) notFound();
  return <CustomerDetailScreen id={id} />;
}
