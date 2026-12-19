import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { TracesScreen } from "@/components/admin/traces";
import { isoDate, isUuid, pageNumber, text } from "@/lib/admin/params";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.traces");
  return { title: `${t("title")} · Mirra` };
}

// Screen A12 (UC28; plan C10 rule 19): Admin only. The filter is in the address.
export default async function TracesPage({ searchParams }: PageProps<"/admin/traces">) {
  const params = await searchParams;
  const userId = text(params.user_id);
  const known = userId !== undefined && isUuid(userId);
  return (
    <TracesScreen
      ignoredUser={userId !== undefined && !known}
      filter={{
        userId: known ? userId : undefined,
        from: isoDate(params.from),
        to: isoDate(params.to),
        flagged: params.flagged === "true",
        page: pageNumber(params.page),
      }}
    />
  );
}
