import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import { discountPercent, sameColor } from "@/lib/catalog/format";
import type { ProductCardData } from "@/lib/catalog/schemas";

import { CatalogLink } from "./catalog-link";
import { Price } from "./price";
import { ProductPhoto } from "./product-photo";

export type ProductCardProps = {
  product: ProductCardData;
  /** False while try-on is switched off (`tryon.enabled`). */
  showTryOn?: boolean;
  /** Set for the newest products, which say so. */
  isNew?: boolean;
  /** The heading level under the section the card is in. */
  heading?: "h2" | "h3";
  eager?: boolean;
  /** The colour the list is filtered for: its photo is shown and the product opens on it. */
  color?: string;
};

export function ProductCard({
  product,
  showTryOn = true,
  isNew = false,
  heading: Heading = "h2",
  eager,
  color,
}: ProductCardProps) {
  const t = useTranslations("catalog");
  const chosen = color
    ? product.variants.find((variant) => sameColor(variant.color, color))?.color
    : undefined;
  const photo =
    product.images.find((image) => chosen && image.color === chosen) ?? product.images[0];
  const query = chosen ? `?${new URLSearchParams({ color: chosen })}` : "";
  const discount = discountPercent(product.price, product.sale_price);
  return (
    <article className="group relative flex h-full flex-col">
      <div className="relative aspect-product overflow-hidden bg-image">
        {/* The name under the photo says what it is. */}
        {photo ? <ProductPhoto src={photo.url} alt="" eager={eager} /> : null}
      </div>
      <div className="flex flex-col gap-0.5 px-2.5 pt-2.5">
        {/* The try-on badge stays off the photo, so the model is never covered. */}
        <div className="flex min-h-5 items-center justify-between gap-2">
          <p className="text-caption text-muted">{t("brand")}</p>
          {showTryOn && product.try_on_enabled ? (
            <Badge tone="ai" className="shrink-0">
              {t("tryOnBadge")}
            </Badge>
          ) : null}
        </div>
        <Heading className="text-small font-normal">
          {/* The link covers the whole card. */}
          <CatalogLink
            href={`/products/${product.slug}${query}`}
            className="underline-offset-4 outline-none group-hover:underline after:absolute after:inset-0 focus-visible:after:outline-2 focus-visible:after:outline-wine"
          >
            {/* The trade name in both languages (B4); no room for the Vietnamese one. */}
            {product.name}
          </CatalogLink>
        </Heading>
        <Price price={product.price} salePrice={product.sale_price} />
      </div>
      {/* After the text, so a screen reader hears the name first. */}
      <div className="pointer-events-none absolute inset-x-2 top-2 flex flex-wrap items-start gap-1">
        {discount ? <Badge>{t("discount", { percent: discount })}</Badge> : null}
        {isNew && !discount ? <Badge>{t("newBadge")}</Badge> : null}
      </div>
    </article>
  );
}
