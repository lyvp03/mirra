"use client";

// The sets the assistant put together (S24 OutfitCard, UC31, B7 4-3). "Thêm cả set" (UC31 4a)
// asks for a size per item, read from the product pages, and adds through the cart; "Thử cả set"
// (UC32, plan C10 rule 16) opens the try-on box with both variants, for a verified Customer when
// every item can be tried on. Names and reasons come from the model and the catalog: text only.
import { Sparkles } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { SizeChoice } from "@/components/cart/size-choice";
import { ProductPhoto } from "@/components/shop/product-photo";
import { Button } from "@/components/ui/button";
import { formatVnd } from "@/lib/catalog/format";
import { photoUrl, productHref } from "@/lib/chat/links";
import type { OutfitCard, OutfitItem, OutfitSet } from "@/lib/chat/schemas";
import { useTryOn, useTryOnAccess } from "@/lib/tryon/context";

export function OutfitCardView({ card, onLeave }: { card: OutfitCard; onLeave: () => void }) {
  return (
    <>
      {card.sets.map((set, index) => (
        <OutfitSetView
          key={`${card.outfit_id}-${set.index}`}
          set={set}
          number={index + 1}
          total={card.sets.length}
          onLeave={onLeave}
        />
      ))}
    </>
  );
}

function OutfitSetView({
  set,
  number,
  total,
  onLeave,
}: {
  set: OutfitSet;
  number: number;
  total: number;
  onLeave: () => void;
}) {
  const t = useTranslations("chat.outfit");
  const [picking, setPicking] = useState(false);
  const tryOn = useTryOn();
  const ready = useTryOnAccess() === "ready";
  const canTry =
    ready &&
    tryOn !== null &&
    set.items.length > 0 &&
    set.items.every((item) => item.try_on_enabled);
  const sum = set.items.reduce((amount, item) => amount + item.price, 0);
  return (
    <section
      aria-label={t("setOf", { number, total })}
      className="shrink-0 overflow-hidden rounded-chat border border-border"
    >
      <div className="flex items-center justify-between gap-3 border-b border-border px-3 py-2 text-caption text-muted">
        <span className="inline-flex items-center gap-1 font-semibold text-ai-dark">
          <Sparkles aria-hidden className="size-3.5" />
          {t("title")}
        </span>
        <span>{t("count", { number, total })}</span>
      </div>
      <ul className="grid grid-cols-2 gap-2 p-3">
        {set.items.map((item, index) => (
          <li key={`${index}-${item.variant_id}`} className="flex min-w-0 flex-col gap-1 text-caption">
            <Item item={item} onLeave={onLeave} />
          </li>
        ))}
      </ul>
      <div className="flex flex-col gap-2 border-t border-border p-3 text-small">
        {set.reason ? (
          <p className="text-caption wrap-anywhere text-muted">{set.reason}</p>
        ) : null}
        <p className="font-medium">{t("total", { total: formatVnd(sum) })}</p>
        {picking ? (
          <SizeChoice
            items={set.items}
            onCancel={() => setPicking(false)}
            onLeave={onLeave}
          />
        ) : (
          <div className={canTry ? "grid grid-cols-2 gap-2" : "flex flex-col"}>
            <Button size="sm" onClick={() => setPicking(true)}>
              {t("addAll")}
            </Button>
            {canTry ? (
              <Button
                size="sm"
                className="bg-ai-dark hover:bg-ai-dark/85"
                onClick={() =>
                  tryOn?.open({
                    items: set.items.map((item) => ({
                      slug: item.product_slug,
                      color: item.color,
                      variantId: item.variant_id,
                    })),
                    mode: "photo",
                  })
                }
              >
                {t("tryAll")}
              </Button>
            ) : null}
          </div>
        )}
      </div>
    </section>
  );
}

function Item({ item, onLeave }: { item: OutfitItem; onLeave: () => void }) {
  const t = useTranslations("chat.outfit");
  const photo = photoUrl(item.image_url);
  const href = productHref(item.product_slug);
  const name = t("item", { name: item.name, color: item.color });
  return (
    <>
      <div className="relative aspect-product bg-image">
        {photo ? <ProductPhoto src={photo} alt="" /> : null}
      </div>
      {href ? (
        <Link
          href={href}
          prefetch={false}
          onClick={onLeave}
          className="line-clamp-2 wrap-anywhere underline-offset-2 hover:underline"
        >
          {name}
        </Link>
      ) : (
        <p className="line-clamp-2 wrap-anywhere">{name}</p>
      )}
      <p>{formatVnd(item.price)}</p>
      {item.in_stock ? null : <p className="text-muted">{t("soldOut")}</p>}
    </>
  );
}
