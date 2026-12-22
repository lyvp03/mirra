import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AssistantScreen } from "@/components/admin/assistant";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.assistant");
  return { title: `${t("title")} · Mirra` };
}

// Mirra AI for Staff and Admin (UC15, ADR 0042): the chat with a watch column beside it.
export default function AssistantPage() {
  return <AssistantScreen />;
}
