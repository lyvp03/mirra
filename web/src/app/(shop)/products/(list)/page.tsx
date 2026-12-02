import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { Breadcrumb } from "@/components/shop/breadcrumb";
import { CatalogError } from "@/components/shop/catalog-error";
import { ProductGrid } from "@/components/shop/product-grid";
import { ProductList } from "@/components/shop/product-list";
import { ApiError } from "@/lib/api";
import { parseFilters, type CatalogFilters } from "@/lib/catalog/filters";
import { listSubject } from "@/lib/catalog/menu";
import type { Category } from "@/lib/catalog/schemas";
import {
  getCategories,
  getListedProducts,
  getSettingsOrUnknown,
  orElse,
} from "@/lib/catalog/server";

async function headingOf(filters: CatalogFilters, categories: Category[]): Promise<string> {
  const t = await getTranslations("list");
  const subject = listSubject(filters, categories);
  switch (subject.kind) {
    case "search":
      return t("results", { q: subject.q });
    case "category":
      return subject.name;
    default:
      return t(subject.kind);
  }
}

export async function generateMetadata({
  searchParams,
}: PageProps<"/products">): Promise<Metadata> {
  const filters = parseFilters(await searchParams);
  const heading = await headingOf(filters, await orElse(getCategories(), []));
  return { title: `${heading} · Mirra` };
}

// Screens S02, S02b and the results of S03.
export default async function ProductsPage({ searchParams }: PageProps<"/products">) {
  const filters = parseFilters(await searchParams);
  const [categories, settings, list] = await Promise.all([
    // The list does without the names of the categories if it must.
    orElse(getCategories(), []),
    getSettingsOrUnknown(),
    getListedProducts(filters).catch((error: unknown) => {
      if (error instanceof ApiError) return error;
      throw error;
    }),
  ]);
  if (list instanceof ApiError) return <CatalogError code={list.code} />;

  const t = await getTranslations("catalog");
  const heading = await headingOf(filters, categories);
  return (
    <div className="pt-3 pb-4">
      <Breadcrumb crumbs={[{ label: t("home"), href: "/" }, { label: heading }]} />
      <h1 className="py-4 text-title-mobile wrap-break-word md:text-title">{heading}</h1>
      <ProductList
        filters={filters}
        categories={categories}
        total={list.total}
        shown={list.items.length}
        showTryOn={settings.tryOnEnabled}
      >
        <ProductGrid
          products={list.items}
          showTryOn={settings.tryOnEnabled}
          color={filters.color ?? undefined}
          eagerCount={6}
          className="md:grid-cols-3 lg:grid-cols-4 page-xl:group-data-[columns=6]/list:grid-cols-6"
        />
      </ProductList>
    </div>
  );
}
