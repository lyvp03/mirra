import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ProductsTable } from "@/components/admin/products-table";
import { PRODUCT_STATUSES, type ProductStatus } from "@/lib/admin/catalog-schemas";
import { pageNumber, text } from "@/lib/admin/params";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.products");
  return { title: `${t("title")} · Mirra` };
}

const isStatus = (value: unknown): value is ProductStatus =>
  typeof value === "string" && (PRODUCT_STATUSES as readonly string[]).includes(value);

// Screen A03; the filters are in the address (plan C8 D19).
export default async function ProductsPage({ searchParams }: PageProps<"/admin/products">) {
  const { q, category, status, priced, page } = await searchParams;
  return (
    <ProductsTable
      filter={{
        q: text(q)?.slice(0, 100), // core's limit for the search
        category: text(category),
        status: isStatus(status) ? status : undefined,
        unpriced: priced === "false",
        page: pageNumber(page),
      }}
    />
  );
}
