import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import { listHref } from "@/lib/catalog/filters";
import type { HomeRow } from "@/lib/catalog/home";

import { CatalogLink } from "./catalog-link";
import { ProductGrid } from "./product-grid";
import { ProductPhoto } from "./product-photo";
import { SectionHeader } from "./section-header";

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
