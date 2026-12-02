import { Sparkles } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { Price } from "@/components/shop/price";
import { ProductPhoto } from "@/components/shop/product-photo";
import { Button } from "@/components/ui/button";
import { formatVnd } from "@/lib/catalog/format";
import { photoUrl, productHref } from "@/lib/chat/links";
import type { ProductCardItem, ProductsCard } from "@/lib/chat/schemas";
import { cn } from "@/lib/utils";

/**
 * The products of an answer (B7 4-3), with the prices of the moment it was made. No try-on
 * button until the try-on screens (C10): `open_tryon` cards link to the product page (plan C4).
 */
export function ProductsCardView({
  card,
  onLeave,
}: {
  card: ProductsCard;
  /** A product page is about to open. */
  onLeave: () => void;
}) {
  const t = useTranslations("chat.card");
  if (!card.items.length) return null;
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
        <span>{t("count", { count: card.items.length })}</span>
      </div>
      <ul className="grid auto-cols-[8.25rem] grid-flow-col gap-2 overflow-x-auto p-3">
        {card.items.map((item, index) => (
          <li key={`${index}-${item.slug}`} className="flex min-w-0 flex-col gap-1 text-caption">
            <Item item={item} onLeave={onLeave} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function Item({ item, onLeave }: { item: ProductCardItem; onLeave: () => void }) {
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
      <p className="line-clamp-2 wrap-anywhere">{item.name}</p>
      {before !== null && before > item.price ? (
        // As on the list's cards (mockup S24): the price paid, then the earlier one struck through.
        <Price price={before} salePrice={item.price} className="text-caption" />
      ) : (
        <p className={cn(onSale && "text-sale")}>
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
    </>
  );
}
