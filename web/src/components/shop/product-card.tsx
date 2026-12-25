"use client";

import { useMutation } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ShoppingBag } from "lucide-react";
import { useTranslations } from "next-intl";
import { type PointerEvent, useEffect, useRef, useState } from "react";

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
  /** Kept for callers; the card no longer shows a try-on badge (the product page does). */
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

/** The badges of a card are read at a glance from a grid of photos: bigger and bolder than a tag. */
const LOUD_BADGE = "px-2 py-1 text-caption font-bold uppercase tracking-wide shadow-md";

/** How long each photo stays while the mouse rests on the photo. */
export const HOVER_PHOTO_MS = 900;
/** The longest wait for the next photo to load before the first change. */
export const FIRST_PHOTO_MS = 200;

export function ProductCard({
  product,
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
  // The photo shown, and the one it fades in over (kept opaque beneath it until the next change).
  const [view, setView] = useState({ index: 0, under: -1 });
  const index = view.index;
  const show = (next: (now: number) => number) =>
    setView((now) => ({ index: next(now.index), under: now.index }));
  const chosen = picked ?? filtered;
  const active = chosen ?? product.images[0]?.color ?? colors[0]?.value;
  const photos = photosOf(product, active);
  const at = index % photos.length || 0;
  const under = view.under < 0 ? -1 : view.under % photos.length;
  // Every photo of the colour is in the page once the mouse has come: the next is loaded before
  // its turn, and they fade into each other. Before that, only the one shown is fetched.
  const [warm, setWarm] = useState(false);
  const cycle = useRef<number | null>(null);
  const first = useRef<number | null>(null);
  const onPhoto = useRef(false);
  const photoBox = useRef<HTMLDivElement>(null);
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

  function stopCycle() {
    if (cycle.current !== null) window.clearInterval(cycle.current);
    if (first.current !== null) window.clearTimeout(first.current);
    cycle.current = first.current = null;
  }

  function startCycle() {
    stopCycle();
    // Started by the mouse and stopped when it leaves, so it runs with reduced motion too: a fade
    // is no movement.
    cycle.current = window.setInterval(() => show((now) => now + 1), HOVER_PHOTO_MS);
  }

  useEffect(() => stopCycle, []);

  /**
   * The link's cover lies over the whole card, so the photo never sees the mouse itself: the card
   * follows the mouse and pages only while it is over the photo, not over the name or the swatches.
   * A mouse only: on a touch screen the photo stays, and the tap opens the product.
   */
  function follow(event: PointerEvent) {
    if (event.pointerType !== "mouse") return;
    const box = photoBox.current?.getBoundingClientRect();
    const inside =
      !!box &&
      event.clientX >= box.left &&
      event.clientX < box.right &&
      event.clientY >= box.top &&
      event.clientY < box.bottom;
    if (inside && !onPhoto.current) enterPhoto();
    else if (!inside && onPhoto.current) leavePhoto();
  }

  function enterPhoto() {
    onPhoto.current = true;
    if (photos.length < 2) return;
    setWarm(true);
    stopCycle();
    // The next photo starts loading now; it fades in once it is there, or after a short wait.
    const next = photos[(at + 1) % photos.length].url;
    const go = () => {
      if (first.current === null || !onPhoto.current) return;
      show((now) => now + 1);
      startCycle();
    };
    first.current = window.setTimeout(go, FIRST_PHOTO_MS);
    const loader = new window.Image();
    loader.onload = go;
    loader.src = next;
  }

  function leavePhoto() {
    onPhoto.current = false;
    if (cycle.current === null && first.current === null && index === 0) return;
    stopCycle();
    if (at !== 0) show(() => 0);
    else setView({ index: 0, under: -1 });
  }

  function page(step: 1 | -1) {
    show(() => at + step + photos.length);
    // A click gives the photo its full time, also when it comes before the first change by itself.
    if (onPhoto.current) startCycle();
  }

  function choose(option: string) {
    setPicked(option);
    setView({ index: 0, under: -1 });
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
    <article
      onPointerEnter={follow}
      onPointerMove={follow}
      onPointerLeave={() => onPhoto.current && leavePhoto()}
      className="group relative flex h-full flex-col"
    >
      {/*
       * The text comes first in the tree, so a screen reader hears the name first and the
       * keyboard reaches the link before the controls; the photo is placed first to the eye.
       */}
      <div className="flex flex-col gap-0.5 px-2.5 pt-2.5">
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
            className="relative z-20 -ml-3.5 flex flex-wrap gap-0 pt-1 lg:-ml-1 lg:gap-0.5"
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
                className="grid size-11 place-items-center rounded-full lg:size-6 border border-transparent aria-pressed:border-foreground"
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

      <div ref={photoBox} className="relative order-first aspect-product overflow-hidden bg-image">
        {/* The name under the photo says what it is. */}
        {/* One keyed list in both states, so the photo shown is not built again when the rest come. */}
        {photos.map((item, i) =>
          warm || i === at ? (
            <ProductPhoto
              key={item.url}
              src={item.url}
              alt=""
              eager={warm || eager}
              // The one shown fades in on top (from nothing, each time it comes to the front); the
              // one before stays whole beneath it, so the photo never thins to the background.
              className={cn(
                i === at ? "z-[1]" : i === under ? "" : "opacity-0",
                i === at && under >= 0 && under !== at && "animate-[photo-in_350ms_ease-out]",
              )}
            />
          ) : null,
        )}
        {photos.length > 1 ? (
          <>
            <PhotoArrow
              label={t("previousPhoto")}
              side="left"
              onClick={() => page(-1)}
            />
            <PhotoArrow
              label={t("nextPhoto")}
              side="right"
              onClick={() => page(1)}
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
                        "grid h-control-sm min-w-control-sm place-items-center px-1 text-caption",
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
                className="grid size-control-sm shrink-0 place-items-center bg-foreground text-white hover:bg-foreground/85"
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

      {/*
       * After the text, so a screen reader hears the name first. Above the photos (they stack at
       * z-1 and the next one fades in over the last) and below nothing: the link's cover is z-10 and
       * these take no pointer.
       */}
      <div className="pointer-events-none absolute inset-x-2 top-2 z-20 flex flex-wrap items-start gap-1">
        {discount ? (
          <Badge tone="sale" className={LOUD_BADGE}>
            {t("discount", { percent: discount })}
          </Badge>
        ) : null}
        {isNew && !discount ? (
          <Badge tone="new" className={LOUD_BADGE}>
            {t("newBadge")}
          </Badge>
        ) : null}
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
