import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LedgerScreen } from "@/components/admin/ledger";
import { isoDate, pageNumber, text } from "@/lib/admin/params";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.ledgerList");
  return { title: `${t("title")} · Mirra` };
}

// Screen A06.
export default async function LedgerPage({ searchParams }: PageProps<"/admin/inventory/ledger">) {
  const { variant_id, from, to, page } = await searchParams;
  return (
    <LedgerScreen
      filter={{ variantId: text(variant_id), from: isoDate(from), to: isoDate(to), page: pageNumber(page) }}
    />
  );
}
