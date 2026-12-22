"use client";

import { RotateCcw, Truck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";

import { AddToCart } from "@/components/cart/add-to-cart";
import { Accordion } from "@/components/ui/accordion";
import { RatingSummary } from "@/components/reviews/product-reviews";
import { TryOnEntry } from "@/components/tryon/tryon-entry";
import { Badge } from "@/components/ui/badge";
import { compareSizes, discountPercent, formatVnd, sameColor } from "@/lib/catalog/format";
import type { ProductDetail } from "@/lib/catalog/schemas";
import type { FreeRule } from "@/lib/catalog/settings";

import { Gallery } from "./gallery";
import { Price } from "./price";
import { SizeGuide } from "./size-guide";
import { SizePicker } from "./size-picker";
import { SwatchPicker } from "./swatch-picker";

/** The colours and sizes a product comes in, and the photos of each colour. */
function variantsOf(product: ProductDetail) {
  const { variants, images } = product;
  const colors = [...new Set(variants.map((variant) => variant.color))].map((color) => {
    const own = variants.filter((variant) => variant.color === color);
    return {
      value: color,
      label: color,
      hex: own[0].color_hex,
      soldOut: !own.some((variant) => variant.in_stock),
    };
  });
  const sizes = [...new Set(variants.map((variant) => variant.size))].sort(compareSizes);
  const find = (color: string, size: string) =>
    variants.find((variant) => variant.color === color && variant.size === size);
  const photos = (color: string) => {
    const own = images.filter((image) => image.color === color || image.color === null);
    return own.length ? own : images;
  };
  // The colour of the photo the lists show, so the page opens on what was clicked.
  const first = images[0]?.color ?? colors[0]?.value ?? "";
  return { colors, sizes, find, photos, first };
}

type ProductViewProps = {
  product: ProductDetail;
  breadcrumb: ReactNode;
  freeRules: FreeRule[];
  /** The colour to open on, e.g. the one a list was filtered for. */
  wantedColor?: string;
};

/** Screen S04 down to the related products: the photos and everything about the choice. */
export function ProductView({
  product,
  breadcrumb,
  freeRules,
  wantedColor,
}: ProductViewProps) {
  const t = useTranslations("product");
  const catalog = useTranslations("catalog");
  const { colors, sizes, find, photos, first } = variantsOf(product);
  const [color, setColor] = useState(
    () =>
      colors.find((option) => wantedColor && sameColor(option.value, wantedColor))?.value ??
      first,
  );
  const [picked, setPicked] = useState<string | null>(null);

  const buyable = (size: string) => find(color, size)?.in_stock === true;
  // A product with one size needs no choosing; a size the colour lacks is dropped.
  const wanted = picked ?? (sizes.length === 1 ? sizes[0] : null);
  const size = wanted && buyable(wanted) ? wanted : null;
  const variant = size ? find(color, size) : undefined;
  // The trade name in both languages (B4); the Vietnamese one is a second line.
  const name = product.name;
  const nameVi = product.name_vi && product.name_vi !== name ? product.name_vi : null;
  const discount = discountPercent(product.price, product.sale_price);
  const soldOut = colors.every((option) => option.soldOut);

  const freeShipping = freeRules.map((rule) =>
    rule.maxKm === null
      ? t("freeAnywhere", { amount: formatVnd(rule.minSubtotal) })
      : t("freeWithin", { amount: formatVnd(rule.minSubtotal), km: rule.maxKm }),
  );

  return (
    <div className="grid gap-4 max-md:pb-(--bottom-bar,0px) md:grid-cols-[minmax(0,4fr)_minmax(0,3fr)] md:items-start md:gap-8 md:pt-4 page-xl:gap-12">
      <div className="-mx-4 md:mx-0">
        <Gallery
          key={color}
          images={photos(color)}
          name={name}
          badge={
            discount ? (
              <Badge tone="sale" className="px-2 py-1 text-caption font-bold shadow-md">
                {catalog("discount", { percent: discount })}
              </Badge>
            ) : null
          }
        />
      </div>

      <div className="flex min-w-0 flex-col gap-4 md:sticky md:top-4 md:pb-16">
        {breadcrumb}
        <div className="flex flex-col gap-2">
          <div className="flex flex-col gap-1">
            <h1 className="text-title-mobile md:text-title">{name}</h1>
            {nameVi ? (
              <p lang="vi" className="text-body text-muted">
                {nameVi}
              </p>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <RatingSummary average={product.rating_avg} count={product.rating_count} />
            {product.sold_count > 0 ? (
              <>
                <span aria-hidden className="h-3 w-px bg-border" />
                <span className="text-small text-muted">
                  {t("sold", { count: product.sold_count })}
                </span>
              </>
            ) : null}
          </div>
          <Price
            price={product.price}
            salePrice={product.sale_price}
            className="text-section"
          />
        </div>

        {colors.length ? (
          <SwatchPicker
            legend={t("colorChosen", { color })}
            options={colors}
            value={color}
            onChange={setColor}
            soldOutLabel={t("soldOut")}
          />
        ) : null}

        <div className="relative">
          {sizes.length ? (
            <SizePicker
              legend={t("size")}
              options={sizes.map((option) => ({
                value: option,
                label: option,
                soldOut: !buyable(option),
              }))}
              value={size}
              onChange={setPicked}
              soldOutLabel={t("soldOut")}
            />
          ) : null}
          {/* Level with the "Size" label, after the sizes for the keyboard. */}
          <div className="absolute -top-4 right-0">
            <SizeGuide chart={product.size_chart} product={product.slug} />
          </div>
          {/* Always there, so a screen reader hears the line appear. */}
          <p role="status" className="mt-2 text-small text-warning empty:mt-0">
            {soldOut
              ? t("allSoldOut")
              : variant?.low_stock
                ? t("lowStock", { count: variant.low_stock, size: variant.size, color })
                : null}
          </p>
        </div>

        {soldOut ? null : (
          <AddToCart
            product={{ slug: product.slug, name }}
            variant={variant ? { id: variant.id, color, size: variant.size } : null}
          />
        )}

        {/* "Khối Thử đồ AI" (B8 S04): the colour shown is the one tried on. */}
        <TryOnEntry item={{ slug: product.slug, color }} enabled={product.try_on_enabled} />

        <ul className="grid gap-2 text-small">
          {freeShipping[0] ? (
            <li className="flex items-start gap-2">
              <Truck aria-hidden className="mt-0.5 size-4 shrink-0" />
              {freeShipping[0]}
            </li>
          ) : null}
          <li className="flex items-start gap-2">
            <RotateCcw aria-hidden className="mt-0.5 size-4 shrink-0" />
            {t("returns")}
          </li>
        </ul>

        <Accordion
          sections={[
            {
              id: "about",
              title: t("about"),
              content: (
                <>
                  <p className="whitespace-pre-line">{product.description}</p>
                  {product.material ? (
                    <p className="mt-2">{t("material", { material: product.material })}</p>
                  ) : null}
                </>
              ),
            },
            {
              id: "shipping",
              title: t("shipping"),
              content: (
                <ul className="flex flex-col gap-1">
                  <li>{t("delivery")}</li>
                  {freeShipping.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                  <li>{t("returns")}</li>
                </ul>
              ),
            },
          ]}
        />
      </div>
    </div>
  );
}
