import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { SupportScreen } from "@/components/admin/support";
import { text } from "@/lib/admin/params";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.support");
  return { title: `${t("title")} · Mirra` };
}

// "Hỗ trợ khách" (ADR 0046): Staff and Admin read a conversation by its support code. The code is
// in the address, so a reload keeps it.
export default async function SupportPage({ searchParams }: PageProps<"/admin/support">) {
  const params = await searchParams;
  return <SupportScreen code={text(params.code) ?? ""} />;
}
