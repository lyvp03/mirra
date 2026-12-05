import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ReportsScreen } from "@/components/admin/reports";
import { reportPeriod, vietnamToday } from "@/lib/admin/report-period";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.reports");
  return { title: `${t("title")} · Mirra` };
}

// Screen A10 (UC26): Admin only. The period is in the address, read here once, so the browser
// and the server agree on "today".
export default async function ReportsPage({ searchParams }: PageProps<"/admin/reports">) {
  const { period, from, to } = await searchParams;
  return <ReportsScreen period={reportPeriod({ period, from, to }, vietnamToday())} />;
}
