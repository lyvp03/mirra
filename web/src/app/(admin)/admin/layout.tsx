import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AdminFrame } from "@/components/admin/admin-frame";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin");
  return { title: `${t("title")} · Mirra`, robots: { index: false } };
}

// The back office (B3 2-4 `app/(admin)/admin`): no shop header, its own sidebar. The screens
// load their data in the browser (B5 2-1 point 5); the frame guards them (ADR 0015).
export default function AdminLayout({ children }: LayoutProps<"/admin">) {
  return <AdminFrame>{children}</AdminFrame>;
}
