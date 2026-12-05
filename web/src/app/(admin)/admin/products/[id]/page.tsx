import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ProductEditorScreen } from "@/components/admin/product-editor";
import { pageNumber } from "@/lib/admin/params";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.products");
  return { title: `${t("title")} · Mirra` };
}

// Screen A04 of an existing product (UC17, UC22), named by its id (B5 3-3).
export default async function ProductPage({ params, searchParams }: PageProps<"/admin/products/[id]">) {
  const { id } = await params;
  const { created, photos_failed } = await searchParams;
  return (
    <ProductEditorScreen
      id={id}
      created={created === "1"}
      photosFailed={photos_failed === undefined ? 0 : pageNumber(photos_failed)}
    />
  );
}
