import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { Breadcrumb } from "@/components/shop/breadcrumb";
import { CatalogError } from "@/components/shop/catalog-error";
import { ProductGrid } from "@/components/shop/product-grid";
import { ProductReviews } from "@/components/reviews/product-reviews";
import { ProductView } from "@/components/shop/product-view";
import { SectionHeader } from "@/components/shop/section-header";
import { ApiError } from "@/lib/api";
import { apiQuery, listHref, NO_FILTERS } from "@/lib/catalog/filters";
import type { ProductDetail } from "@/lib/catalog/schemas";
import {
  getCategories,
  getProduct,
  getProducts,
  getReviews,
  getSettingsOrUnknown,
  orElse,
} from "@/lib/catalog/server";

const RELATED = 6;

/** The product, or the error core-api answered with. */
async function read(slug: string): Promise<ProductDetail | ApiError> {
  try {
    return await getProduct(slug);
  } catch (error) {
    if (error instanceof ApiError) return error;
    throw error;
  }
}

export async function generateMetadata({
  params,
}: PageProps<"/products/[slug]">): Promise<Metadata> {
  const product = await read((await params).slug);
  if (product instanceof ApiError) return {};
  // The trade name is the product's name in both languages (B4).
  return { title: `${product.name} · Mirra`, description: product.description };
}

// Screens S04 and S04b. No loading screen here: it would send "200" before an unknown product
// can answer "404".
export default async function ProductPage({
  params,
  searchParams,
}: PageProps<"/products/[slug]">) {
  const product = await read((await params).slug);
  const { color } = await searchParams;
  const wantedColor = typeof color === "string" ? color : undefined;
  if (product instanceof ApiError) {
    // Hidden and unknown products look the same, and so does an address core-api refuses.
    if (product.status === 404 || product.code === "VALIDATION_ERROR") notFound();
    return <CatalogError code={product.code} />;
  }
  const [categories, settings, similar, reviews] = await Promise.all([
    orElse(getCategories(), []),
    getSettingsOrUnknown(),
    // One more than shown, as the product itself is likely among them.
    orElse(
      getProducts(
        apiQuery({ ...NO_FILTERS, categories: [product.category] }, 1, RELATED + 1),
      ),
      null,
    ),
    // The page stands without them: the block then offers to read them in the browser.
    orElse(getReviews(product.slug), null),
  ]);
  const t = await getTranslations("catalog");
  const productText = await getTranslations("product");
  const category = categories.find((item) => item.slug === product.category);
  const related = (similar?.items ?? [])
    .filter((item) => item.id !== product.id)
    .slice(0, RELATED);

  return (
    <div className="flex flex-col gap-12 pb-4 md:gap-16">
      <ProductView
        // Another colour in the address starts the choice afresh.
        key={`${product.id} ${wantedColor ?? ""}`}
        product={product}
        wantedColor={wantedColor}
        freeRules={settings.freeRules ?? []}
        breadcrumb={
          <Breadcrumb
            crumbs={[
              { label: t("home"), href: "/" },
              ...(category
                ? [{ label: category.name, href: listHref({ categories: [category.slug] }) }]
                : []),
              { label: product.name },
            ]}
          />
        }
      />
      {/* After "Mirra phối cùng" and before "Có thể bạn sẽ thích" (B8 S04). */}
      <ProductReviews
        key={product.id}
        slug={product.slug}
        average={product.rating_avg}
        count={product.rating_count}
        first={reviews}
      />
      {related.length ? (
        <section>
          <SectionHeader
            title={productText("related")}
            href={listHref({ categories: [product.category] })}
          />
          <ProductGrid
            products={related}
            showTryOn={settings.tryOnEnabled}
            heading="h3"
            className="md:grid-cols-3 page-xl:grid-cols-6"
          />
        </section>
      ) : null}
    </div>
  );
}
