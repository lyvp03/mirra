import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StaffScreen } from "@/components/admin/staff";
import { pageNumber } from "@/lib/admin/params";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.staff");
  return { title: `${t("title")} · Mirra` };
}

// Screen A09 (UC25): Admin only.
export default async function StaffPage({ searchParams }: PageProps<"/admin/staff">) {
  const { page } = await searchParams;
  return <StaffScreen page={pageNumber(page)} />;
}
