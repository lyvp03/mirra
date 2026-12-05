import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { TraceDetailScreen } from "@/components/admin/traces";
import { isUuid } from "@/lib/admin/params";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.traces");
  return { title: `${t("title")} · Mirra` };
}

// One conversation of A12 with its messages, actions, costs and spans (UC28).
export default async function TracePage({ params }: PageProps<"/admin/traces/[id]">) {
  const { id } = await params;
  if (!isUuid(id)) notFound();
  return <TraceDetailScreen id={id} />;
}
