"use client";

import { Sparkles } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect } from "react";

import { Price } from "@/components/shop/price";
import { ProductPhoto } from "@/components/shop/product-photo";
import { Button } from "@/components/ui/button";
import { formatVnd } from "@/lib/catalog/format";
import { photoUrl, productHref } from "@/lib/chat/links";
import type { ProductCardItem, ProductsCard } from "@/lib/chat/schemas";
import { useTryOn, useTryOnAccess } from "@/lib/tryon/context";
import { cn } from "@/lib/utils";

import { named } from "./highlight";

/** The `open_tryon` cards that opened the box already: never twice, whatever re-renders. */
const opened = new WeakSet<ProductsCard>();

/**
 * The products of an answer (B7 4-3), with the prices of the moment it was made, and "Thử đồ"
 * for a verified Customer on products that can be tried on (plan C10 rule 16). An `open_tryon`
 * card opens the box by itself once, on its first product that can be tried on (D5), when it
 * arrives live; a card read back from the history never does.
 */
export function ProductsCardView({
  card,
  onLeave,
  live,
  said,
}: {
  card: ProductsCard;
  /** The words of the answer the card belongs to, once whole: the card then shows what they name. */
  said?: string;
  /** A product page is about to open. */
  onLeave: () => void;
  /** The card belongs to the answer arriving now, not to the history. */
  live?: boolean;
}) {
  const t = useTranslations("chat.card");
  const tryOn = useTryOn();
  const ready = useTryOnAccess() === "ready";
  const first = card.items.find((item) => item.try_on_enabled);
  useEffect(() => {
    if (!live || card.action !== "open_tryon" || !ready || !first || !tryOn) return;
    if (opened.has(card)) return;
    opened.add(card);
    tryOn.open({ items: [{ slug: first.slug }], mode: "photo" });
  }, [live, card, ready, first, tryOn]);
  const items = named(card.items, said);
  if (!items.length) return null;
  return (
    <section
      aria-label={t("title")}
      className="shrink-0 overflow-hidden rounded-chat border border-border"
    >
      <div className="flex items-center justify-between gap-3 border-b border-border px-3 py-2 text-caption text-muted">
        <span className="inline-flex items-center gap-1 font-semibold text-ai-dark">
          <Sparkles aria-hidden className="size-3.5" />
          {t("title")}
        </span>
        <span>{t("count", { count: items.length })}</span>
      </div>
      <ul className="grid auto-cols-[8.25rem] grid-flow-col gap-2 overflow-x-auto p-3">
        {items.map((item, index) => (
          <li key={`${index}-${item.slug}`} className="flex min-w-0 flex-col gap-1 text-caption">
            <Item
              item={item}
              onLeave={onLeave}
              onTryOn={
                ready && item.try_on_enabled && tryOn
                  ? () =>
                      tryOn.open({
                        items: [{ slug: item.slug }],
                        mode: "photo",
                      })
                  : null
              }
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

function Item({
  item,
  onLeave,
  onTryOn,
}: {
  item: ProductCardItem;
  onLeave: () => void;
  onTryOn: (() => void) | null;
}) {
  const t = useTranslations("chat.card");
  const catalog = useTranslations("catalog");
  const photo = photoUrl(item.thumbnail_url);
  const href = productHref(item.slug);
  const onSale = item.sale_price !== null;
  const before = item.original_price ?? null;
  return (
    <>
      <div className="relative aspect-product bg-image">
        {photo ? <ProductPhoto src={photo} alt="" /> : null}
      </div>
      <p className="line-clamp-2 text-small leading-snug font-semibold wrap-anywhere">
        {item.name}
      </p>
      {before !== null && before > item.price ? (
        // As on the list's cards (mockup S24): the price paid, then the earlier one struck through.
        <Price
          price={before}
          salePrice={item.price}
          className="text-caption [&>span:first-child]:font-semibold"
        />
      ) : (
        <p className={cn("font-semibold", onSale && "text-sale")}>
          {onSale ? <span className="sr-only">{catalog("salePrice")} </span> : null}
          {formatVnd(item.price)}
        </p>
      )}
      {item.in_stock ? null : <p className="text-muted">{t("soldOut")}</p>}
      {href ? (
        <Button asChild variant="outline" size="sm" className="mt-auto">
          <Link
            href={href}
            prefetch={false}
            onClick={onLeave}
            aria-label={t("viewOf", { name: item.name })}
          >
            {t("view")}
          </Link>
        </Button>
      ) : null}
      {onTryOn ? (
        <Button
          size="sm"
          className="bg-ai-dark hover:bg-ai-dark/85"
          onClick={onTryOn}
          aria-label={t("tryOnOf", { name: item.name })}
        >
          {t("tryOn")}
        </Button>
      ) : null}
    </>
  );
}
