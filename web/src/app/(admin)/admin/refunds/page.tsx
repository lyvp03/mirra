import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { RefundsScreen } from "@/components/admin/refunds";
import { pageNumber } from "@/lib/admin/params";
import { refundStatusSchema } from "@/lib/admin/schemas";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.refundsList");
  return { title: `${t("title")} · Mirra` };
}

// UC23.2: the payments to pay back (the default tab) and those paid back.
export default async function RefundsPage({ searchParams }: PageProps<"/admin/refunds">) {
  const { status, page } = await searchParams;
  return (
    <RefundsScreen
      status={refundStatusSchema.safeParse(status).data ?? "REFUND_REQUIRED"}
      page={pageNumber(page)}
    />
  );
}
