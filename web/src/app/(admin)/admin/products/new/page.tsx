import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { NewProductScreen } from "@/components/admin/product-editor";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admin.products.editor");
  return { title: `${t("newTitle")} · Mirra` };
}

// Screen A04 for a new product (UC17.1, UC18).
export default function NewProductPage() {
  return <NewProductScreen />;
}
