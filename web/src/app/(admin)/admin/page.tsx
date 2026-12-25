import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { DashboardScreen } from "@/components/admin/dashboard";
import { dashboardPeriod } from "@/lib/admin/dashboard-period";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.dashboard");
  return { title: `${t("title")} · Mirra` };
}

// The back office opens on the dashboard (ADR 0052). Its period is in the address.
export default async function AdminPage({ searchParams }: PageProps<"/admin">) {
  const { period } = await searchParams;
  return <DashboardScreen period={dashboardPeriod(period)} />;
}
