import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CustomersScreen } from "@/components/admin/customers";
import { customerStatusSchema } from "@/lib/admin/account-schemas";
import { pageNumber, text } from "@/lib/admin/params";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.customers");
  return { title: `${t("title")} · Mirra` };
}

// Screen A08 (UC24). The tab, the search and the page are in the address.
export default async function CustomersPage({ searchParams }: PageProps<"/admin/customers">) {
  const { status, q, page } = await searchParams;
  return (
    <CustomersScreen
      filter={{
        status: customerStatusSchema.safeParse(status).data,
        q: text(q)?.slice(0, 100),
        page: pageNumber(page),
      }}
    />
  );
}
