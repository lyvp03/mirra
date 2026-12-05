import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { MyTryOn } from "@/components/tryon/my-tryon";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("tryon.history");
  return { title: `${t("title")} · Mirra` };
}

// Screen S23 (UC14). The page is in the address; the photos and results are read in the browser
// with the session (B5 2-1 point 5).
export default async function TryOnHistoryPage({ searchParams }: PageProps<"/account/try-on">) {
  const { page } = await searchParams;
  const number = typeof page === "string" ? Number.parseInt(page, 10) : 1;
  return <MyTryOn page={Number.isInteger(number) && number > 0 ? number : 1} />;
}
