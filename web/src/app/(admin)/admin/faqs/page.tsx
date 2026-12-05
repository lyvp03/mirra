import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { FaqsScreen } from "@/components/admin/faqs";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.faqs");
  return { title: `${t("title")} · Mirra` };
}

// Screen A07 (UC21; plan C8 D1): the FAQs, or the policies with `?kind=POLICY`.
export default async function FaqsPage({ searchParams }: PageProps<"/admin/faqs">) {
  const { kind } = await searchParams;
  return <FaqsScreen kind={kind === "POLICY" ? "POLICY" : "FAQ"} />;
}
