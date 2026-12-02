import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CatalogError } from "@/components/shop/catalog-error";
import { FaqList } from "@/components/shop/faq-list";
import { ApiError } from "@/lib/api";
import type { Faq } from "@/lib/faqs/schemas";
import { getFaqs } from "@/lib/faqs/server";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("faq");
  return { title: `${t("title")} · Mirra` };
}

// Screen S25.
export default async function FaqPage() {
  let items: Faq[];
  try {
    items = await getFaqs();
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    return <CatalogError code={error.code} />;
  }
  return <FaqList items={items} />;
}
