"use client";

import { useTranslations } from "next-intl";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";

import type { ProductImage } from "@/lib/catalog/schemas";
import { cn } from "@/lib/utils";

import { ProductPhoto } from "./product-photo";

// A 4:5 photo no taller than the window less the header: its height is limited by its width.
const FITS = "md:max-w-[calc((100dvh-8rem)*0.8)]";

const ARROW =
  "absolute top-1/2 grid size-9 -translate-y-1/2 place-items-center bg-background/80 " +
  "hover:bg-background disabled:opacity-30";

/**
 * The photos of one colour: side by side to swipe through on mobile, and from 768 px one large
 * photo with arrows and a row of thumbnails (ADR 0037). Remount it (a `key`) to start again at
 * the first photo.
 */
export function Gallery({
  images,
  name,
  badge,
}: {
  images: ProductImage[];
  name: string;
  badge?: ReactNode;
}) {
  const t = useTranslations("product");
  const strip = useRef<HTMLUListElement>(null);
  const [current, setCurrent] = useState(0);
  const [desktop, setDesktop] = useState(0);
  const several = images.length > 1;

  const shown = Math.min(desktop, Math.max(images.length - 1, 0));

  if (!images.length) {
    return (
      <div
        className={cn("grid aspect-product w-full place-items-center bg-image", FITS)}
      >
        {t("noPhoto")}
      </div>
    );
  }
  return (
    // Flush with the left edge of the page like the blocks below; the badge stays on the photo.
    <div className={cn("relative min-w-0 md:w-full", FITS)}>
      <ul
        ref={strip}
        aria-label={t("photos")}
        // A strip that scrolls must be reachable with the keyboard.
        tabIndex={several ? 0 : undefined}
        onScroll={(event) => {
          const { scrollLeft, clientWidth } = event.currentTarget;
          if (clientWidth) setCurrent(Math.round(scrollLeft / clientWidth));
        }}
        className={cn(
          "flex snap-x snap-mandatory overflow-x-auto [scrollbar-width:none]",
          "md:hidden",
        )}
      >
        {images.map((image, index) => (
          <li
            key={image.url}
            className={cn(
              "relative aspect-product w-full shrink-0 snap-center bg-image",
              FITS,
            )}
          >
            <ProductPhoto
              src={image.url}
              alt={t("photoAlt", { name, number: index + 1, total: images.length })}
              eager={index < 2}
            />
          </li>
        ))}
      </ul>
      <div className="hidden md:block">
        <div className="relative aspect-product w-full bg-image">
          <ProductPhoto
            key={images[shown].url}
            src={images[shown].url}
            alt={t("photoAlt", { name, number: shown + 1, total: images.length })}
            eager
          />
          {several ? (
            <>
              <button
                type="button"
                aria-label={t("previousPhoto")}
                disabled={shown === 0}
                onClick={() => setDesktop(shown - 1)}
                className={cn(ARROW, "left-2")}
              >
                <ChevronLeft className="size-5" aria-hidden />
              </button>
              <button
                type="button"
                aria-label={t("nextPhoto")}
                disabled={shown === images.length - 1}
                onClick={() => setDesktop(shown + 1)}
                className={cn(ARROW, "right-2")}
              >
                <ChevronRight className="size-5" aria-hidden />
              </button>
            </>
          ) : null}
        </div>
        {several ? (
          <ul className="mt-2 flex gap-2">
            {images.map((image, index) => (
              <li key={image.url} className="w-16">
                <button
                  type="button"
                  aria-label={t("showPhoto", { number: index + 1 })}
                  aria-current={index === shown ? "true" : undefined}
                  onClick={() => setDesktop(index)}
                  className={cn(
                    "relative block aspect-product w-full bg-image border",
                    index === shown ? "border-foreground" : "border-transparent opacity-70",
                  )}
                >
                  <ProductPhoto src={image.url} alt="" />
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      {badge ? <div className="pointer-events-none absolute top-2 left-2">{badge}</div> : null}
      {several ? (
        <div className="flex justify-center md:hidden">
          {images.map((image, index) => (
            <button
              key={image.url}
              type="button"
              aria-label={t("showPhoto", { number: index + 1 })}
              aria-current={index === current ? "true" : undefined}
              onClick={() => {
                const element = strip.current;
                element?.scrollTo({ left: index * element.clientWidth, behavior: "smooth" });
              }}
              className="grid size-6 place-items-center"
            >
              <span
                className={cn(
                  "size-1.5 rounded-full",
                  index === current ? "bg-foreground" : "bg-border",
                )}
              />
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
