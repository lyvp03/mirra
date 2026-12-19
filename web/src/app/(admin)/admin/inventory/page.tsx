import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { InventoryScreen } from "@/components/admin/inventory";
import { pageNumber, text } from "@/lib/admin/params";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.inventoryList");
  return { title: `${t("title")} · Mirra` };
}

// Screen A05.
export default async function InventoryPage({ searchParams }: PageProps<"/admin/inventory">) {
  const { low_stock, q, category, page } = await searchParams;
  return (
    <InventoryScreen
      filter={{ lowStock: low_stock === "true", q: text(q), category: text(category), page: pageNumber(page) }}
    />
  );
}
