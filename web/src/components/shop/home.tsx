import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import { listHref } from "@/lib/catalog/filters";
import type { HomeRow } from "@/lib/catalog/home";
import type { ProductImage } from "@/lib/catalog/schemas";
import { cn } from "@/lib/utils";

import { CatalogLink } from "./catalog-link";
import { ProductGrid } from "./product-grid";
import { ProductPhoto } from "./product-photo";
import { SectionHeader } from "./section-header";

/** One slide, made of catalog photos beside the words (they are never cropped). */
export function Hero({ photos }: { photos: ProductImage[] }) {
  const t = useTranslations("home.hero");
  return (
    <section className="-mx-4 grid bg-image md:-mx-9 md:grid-cols-2 lg:grid-cols-[2fr_3fr]">
      <div className="order-last flex flex-col items-start justify-end gap-3 px-4 py-6 md:order-none md:p-9">
        <p className="text-caption font-medium tracking-wider uppercase">{t("eyebrow")}</p>
        <h1 className="text-hero-mobile uppercase md:text-hero">{t("title")}</h1>
        <p className="max-w-md">{t("text")}</p>
        <Button asChild className="mt-2">
          <CatalogLink href="/products">{t("action")}</CatalogLink>
        </Button>
      </div>
      {photos.length ? (
        <div className={cn("grid gap-2", photos.length > 1 && "lg:grid-cols-2")}>
          {photos.map((photo, index) => (
            <div
              key={photo.url}
              className={cn(
                "relative aspect-product max-h-160 w-full",
                index > 0 && "hidden lg:block",
              )}
            >
              <ProductPhoto src={photo.url} alt="" eager />
            </div>
          ))}
        </div>
      ) : null}
    </section>
  );
}

export function ProductRow({
  title,
  slugs,
  products,
  showTryOn,
  isNew,
}: {
  title: string;
  /** The categories "see all" leads to; none: every product. */
  slugs: string[];
  products: HomeRow["products"];
  showTryOn: boolean;
  isNew?: boolean;
}) {
  return (
    <section>
      <SectionHeader title={title} href={listHref({ categories: slugs })} />
      <ProductGrid
        products={products}
        showTryOn={showTryOn}
        isNew={isNew}
        heading="h3"
        className="md:grid-cols-4"
      />
    </section>
  );
}

/** A way into a category, with the photo of its newest product. */
export function CategoryBanner({ row }: { row: HomeRow }) {
  const t = useTranslations("home");
  const photo = row.products[0]?.images[0];
  const name = row.name ?? t("tops");
  return (
    <div className="grid grid-cols-2 bg-image">
      <div className="flex flex-col items-start justify-end gap-3 p-4 md:p-6">
        <h2 className="text-subtitle md:text-section">{name}</h2>
        <Button asChild size="sm">
          <CatalogLink
            href={listHref({ categories: row.slugs })}
            aria-label={t("openOf", { name })}
          >
            {t("open")}
          </CatalogLink>
        </Button>
      </div>
      <div className="relative aspect-product">
        {photo ? <ProductPhoto src={photo.url} alt="" /> : null}
      </div>
    </div>
  );
}
