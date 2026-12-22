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

/**
 * A way into a category: the newest product's photo, whole, over a blurred copy of itself that
 * fills the rest of the tile (a crop would cut a bag, whose photo is not 4:5, and bars beside the
 * photo would be the empty space this replaces). The name and the button sit in a white label at the
 * bottom corner, not on a shade over the photo.
 */
export function CategoryBanner({ row }: { row: HomeRow }) {
  const t = useTranslations("home");
  const photo = row.products[0]?.images[0];
  const name = row.name ?? t("tops");
  return (
    <div className="relative aspect-[10/9] overflow-hidden bg-image">
      {photo ? (
        <>
          <ProductPhoto src={photo.url} alt="" className="scale-125 object-cover opacity-50 blur-3xl" />
          <ProductPhoto src={photo.url} alt="" />
        </>
      ) : null}
      <div className="absolute bottom-0 left-0 flex items-center gap-4 bg-background py-3 pr-4 pl-4 md:gap-6 md:py-4 md:pr-6 md:pl-6">
        <h2 className="text-subtitle md:text-section">{name}</h2>
        <Button asChild size="sm">
          {/* The link covers the whole tile. */}
          <CatalogLink
            href={listHref({ categories: row.slugs })}
            aria-label={t("openOf", { name })}
            className="after:absolute after:inset-0"
          >
            {t("open")}
          </CatalogLink>
        </Button>
      </div>
    </div>
  );
}
