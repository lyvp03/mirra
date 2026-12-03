"use client";

import { useMutation } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ShoppingBag } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { useAddProblemText } from "@/components/cart/add-to-cart";
import { Badge } from "@/components/ui/badge";
import { useCartActions, useCartMode } from "@/lib/cart/context";
import { compareSizes, discountPercent, sameColor } from "@/lib/catalog/format";
import type { ProductCardData } from "@/lib/catalog/schemas";
import { cn } from "@/lib/utils";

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

/** The colours a product comes in, in its own order, with the dot and whether any is left. */
function colorsOf(product: ProductCardData) {
  return [...new Set(product.variants.map((variant) => variant.color))].map((color) => {
    const own = product.variants.filter((variant) => variant.color === color);
    return { value: color, hex: own[0].color_hex, soldOut: !own.some((variant) => variant.in_stock) };
  });
}

/** The photos of one colour (and those of every colour); all of them when it has none. */
function photosOf(product: ProductCardData, color: string | undefined) {
  const own = product.images.filter((image) => image.color === color || image.color === null);
  return own.length ? own : product.images;
}

/**
 * Shown over the photo while the pointer is over the card, or while the keyboard is in it. The
 * `hover` variants are for devices that can hover: on a touch screen the bar never shows, and it
 * takes no taps either, so the whole card stays the link it is.
 */
const ON_HOVER =
  "pointer-events-none opacity-0 transition-opacity motion-reduce:transition-none group-hover:pointer-events-auto group-hover:opacity-100 group-has-focus-visible:pointer-events-auto group-has-focus-visible:opacity-100";

export function ProductCard({
  product,
  showTryOn = true,
  isNew = false,
  heading: Heading = "h2",
  eager,
  color,
}: ProductCardProps) {
  const t = useTranslations("catalog");
  const words = useTranslations("product");
  const colors = colorsOf(product);
  const filtered = color
    ? colors.find((option) => sameColor(option.value, color))?.value
    : undefined;
  // A swatch clicked on this card wins over the filter of the list.
  const [picked, setPicked] = useState<string | null>(null);
  const [index, setIndex] = useState(0);
  const chosen = picked ?? filtered;
  const active = chosen ?? product.images[0]?.color ?? colors[0]?.value;
  const photos = photosOf(product, active);
  const photo = photos[Math.min(index, photos.length - 1)];
  const query = chosen ? `?${new URLSearchParams({ color: chosen })}` : "";
  const discount = discountPercent(product.price, product.sale_price);
  const name = product.name;

  const sizes = product.variants
    .filter((variant) => variant.color === active)
    .sort((a, b) => compareSizes(a.size, b.size));
  const buyable = sizes.filter((variant) => variant.in_stock);

  // The quick add: one of the size clicked, with the feedback and refusals of the product page.
  const mode = useCartMode();
  const actions = useCartActions();
  const problemText = useAddProblemText();
  const [missingSize, setMissingSize] = useState(false);
  const firstSize = useRef<HTMLButtonElement>(null);
  const add = useMutation({
    mutationFn: (variant: { id: string; size: string }) =>
      actions.add({ variant_id: variant.id, product_slug: product.slug, quantity: 1 }),
    onSuccess: (_answer, variant) =>
      actions.showAdded({ name, color: active ?? "", size: variant.size }),
  });

  function choose(option: string) {
    setPicked(option);
    setIndex(0);
    setMissingSize(false);
    add.reset();
  }

  function buy(variant: { id: string; size: string }) {
    if (add.isPending) return;
    setMissingSize(false);
    add.mutate(variant);
  }

  function bag() {
    if (buyable.length === 1 && sizes.length === 1) {
      buy(buyable[0]);
      return;
    }
    setMissingSize(true);
    add.reset();
    firstSize.current?.focus();
  }

  const problem = missingSize ? words("pickSize") : add.error ? problemText(add.error) : null;

  return (
    <article className="group relative flex h-full flex-col">
      {/*
       * The text comes first in the tree, so a screen reader hears the name first and the
       * keyboard reaches the link before the controls; the photo is placed first to the eye.
       */}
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
          {/* The link covers the whole card; the controls stand above its cover. */}
          <CatalogLink
            href={`/products/${product.slug}${query}`}
            className="underline-offset-4 outline-none group-hover:underline after:absolute after:inset-0 after:z-10 focus-visible:after:outline-2 focus-visible:after:outline-wine"
          >
            {/* The trade name in both languages (B4); no room for the Vietnamese one. */}
            {name}
          </CatalogLink>
        </Heading>
        <Price price={product.price} salePrice={product.sale_price} />
        {colors.length ? (
          <div
            role="group"
            aria-label={t("colorsOf", { name })}
            className="relative z-20 -ml-1 flex flex-wrap gap-0.5 pt-1"
          >
            {colors.map((option) => (
              <button
                key={option.value}
                type="button"
                aria-label={
                  option.soldOut ? `${option.value}, ${words("soldOut")}` : option.value
                }
                aria-pressed={option.value === active}
                title={option.value}
                onClick={() => choose(option.value)}
                className="grid size-6 place-items-center rounded-full border border-transparent aria-pressed:border-foreground"
              >
                <span
                  aria-hidden
                  className={cn(
                    "size-3.5 rounded-full border border-border",
                    option.soldOut && "opacity-40",
                  )}
                  style={{ backgroundColor: option.hex ?? "var(--color-surface)" }}
                />
              </button>
            ))}
          </div>
        ) : null}
      </div>

      <div className="relative order-first aspect-product overflow-hidden bg-image">
        {/* The name under the photo says what it is. */}
        {photo ? <ProductPhoto src={photo.url} alt="" eager={eager} /> : null}
        {photos.length > 1 ? (
          <>
            <PhotoArrow
              label={t("previousPhoto")}
              side="left"
              onClick={() => setIndex((at) => (at - 1 + photos.length) % photos.length)}
            />
            <PhotoArrow
              label={t("nextPhoto")}
              side="right"
              onClick={() => setIndex((at) => (at + 1) % photos.length)}
            />
          </>
        ) : null}
        {/* Staff and Admin have no cart: nothing to add with. */}
        {mode !== "none" && sizes.length ? (
          <div
            className={cn(
              "absolute inset-x-0 bottom-0 z-20 flex flex-col gap-1 bg-background/95 p-1.5",
              ON_HOVER,
            )}
          >
            <div
              role="group"
              aria-label={t("sizesOf", { name })}
              aria-busy={add.isPending || undefined}
              className="flex items-center gap-1"
            >
              <ul className="flex min-w-0 flex-1 flex-wrap justify-center gap-0.5">
                {sizes.map((variant) => (
                  <li key={variant.id}>
                    <button
                      ref={variant.id === buyable[0]?.id ? firstSize : undefined}
                      type="button"
                      disabled={!variant.in_stock}
                      // One name in one piece: browsers would space out two pieces of text.
                      aria-label={
                        variant.in_stock ? variant.size : `${variant.size}, ${words("soldOut")}`
                      }
                      onClick={() => buy(variant)}
                      className={cn(
                        "grid h-7 min-w-7 place-items-center px-1 text-caption",
                        variant.in_stock
                          ? "hover:bg-foreground hover:text-white"
                          : "text-muted line-through",
                      )}
                    >
                      {variant.size}
                    </button>
                  </li>
                ))}
              </ul>
              <button
                type="button"
                aria-label={t("addToCart", { name })}
                onClick={bag}
                className="grid size-7 shrink-0 place-items-center bg-foreground text-white hover:bg-foreground/85"
              >
                <ShoppingBag aria-hidden className="size-4" />
              </button>
            </div>
            {/* Always there, so a screen reader hears the message appear. */}
            <p role="alert" className="text-center text-caption text-danger empty:hidden">
              {problem}
            </p>
          </div>
        ) : null}
      </div>

      {/* After the text, so a screen reader hears the name first. */}
      <div className="pointer-events-none absolute inset-x-2 top-2 flex flex-wrap items-start gap-1">
        {discount ? <Badge>{t("discount", { percent: discount })}</Badge> : null}
        {isNew && !discount ? <Badge>{t("newBadge")}</Badge> : null}
      </div>
    </article>
  );
}

/** The arrows over the photo, shown with the bar. */
function PhotoArrow({
  label,
  side,
  onClick,
}: {
  label: string;
  side: "left" | "right";
  onClick: () => void;
}) {
  const Icon = side === "left" ? ChevronLeft : ChevronRight;
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      className={cn(
        "absolute top-1/2 z-20 grid size-8 -translate-y-1/2 place-items-center bg-background/80 hover:bg-background",
        side === "left" ? "left-1" : "right-1",
        ON_HOVER,
      )}
    >
      <Icon aria-hidden className="size-4" />
    </button>
  );
}
