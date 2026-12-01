"use client";

import { useTranslations } from "next-intl";
import { useRef, useState, type ReactNode } from "react";

import type { ProductImage } from "@/lib/catalog/schemas";
import { cn } from "@/lib/utils";

import { ProductPhoto } from "./product-photo";

/**
 * The photos of one colour: side by side to swipe through on mobile, stacked from 768 px
 * and two beside each other from 1024 px. Remount it (a `key`) to start again at the first photo.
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
  const several = images.length > 1;

  if (!images.length) {
    return <div className="grid aspect-product place-items-center bg-image">{t("noPhoto")}</div>;
  }
  return (
    <div className="relative min-w-0">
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
          "md:grid md:gap-2 md:overflow-visible",
          several && "lg:grid-cols-2",
        )}
      >
        {images.map((image, index) => (
          <li
            key={image.url}
            className="relative aspect-product w-full shrink-0 snap-center bg-image"
          >
            <ProductPhoto
              src={image.url}
              alt={t("photoAlt", { name, number: index + 1, total: images.length })}
              eager={index < 2}
            />
          </li>
        ))}
      </ul>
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
