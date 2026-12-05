import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { SettingsScreen } from "@/components/admin/settings";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.settings");
  return { title: `${t("title")} · Mirra` };
}

// Screen A11 (UC27): Admin only.
export default function SettingsPage() {
  return <SettingsScreen />;
}
