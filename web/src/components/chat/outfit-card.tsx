"use client";

// The sets the assistant put together (S24 OutfitCard, UC31, B7 4-3). "Thêm cả set" (UC31 4a)
// asks for a size per item, read from the product pages, and adds through the cart; "Thử cả set"
// comes with the try-on screens (C10, ADR 0021). Names and reasons come from the model and the
// catalog: text only.
import { useQueries } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { ProductPhoto } from "@/components/shop/product-photo";
import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";
import { productQuery, useCartActions } from "@/lib/cart/context";
import { compareSizes, formatVnd, sameColor } from "@/lib/catalog/format";
import type { ProductDetail } from "@/lib/catalog/schemas";
import { photoUrl, productHref } from "@/lib/chat/links";
import type { OutfitCard, OutfitItem, OutfitSet } from "@/lib/chat/schemas";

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
          <SizeChoice items={set.items} onCancel={() => setPicking(false)} onLeave={onLeave} />
        ) : (
          <Button size="sm" onClick={() => setPicking(true)}>
            {t("addAll")}
          </Button>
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

/** The in-stock sizes of an item's colour, smallest first. */
function sizesOf(product: ProductDetail | undefined, item: OutfitItem) {
  if (!product) return [];
  return product.variants
    .filter((variant) => sameColor(variant.color, item.color) && variant.in_stock)
    .sort((a, b) => compareSizes(a.size, b.size));
}

type Outcome = { added: number; error: unknown } | null;

/** A size for each item, then every item into the cart. */
function SizeChoice({
  items,
  onCancel,
  onLeave,
}: {
  items: OutfitItem[];
  onCancel: () => void;
  onLeave: () => void;
}) {
  const t = useTranslations("chat.outfit");
  const errors = useTranslations("errors");
  const id = useId();
  const { coreApi } = useAuth();
  const cart = useCartActions();
  const products = useQueries({
    queries: items.map((item) => productQuery(coreApi, item.product_slug)),
  });
  const [chosen, setChosen] = useState<Record<number, string>>({});
  const [adding, setAdding] = useState(false);
  const [outcome, setOutcome] = useState<Outcome>(null);

  const loading = products.some((query) => query.isPending);
  const failed = products.find((query) => query.error)?.error;
  const options = items.map((item, index) => sizesOf(products[index]?.data, item));
  // The variant the assistant chose, while it can be bought; otherwise the visitor chooses.
  const choice = (index: number) =>
    chosen[index] ??
    options[index].find((variant) => variant.id === items[index].variant_id)?.id ??
    "";
  const unavailable = !loading && !failed && options.some((list) => !list.length);
  const complete = items.every((_, index) => choice(index) !== "");
  const done = outcome !== null && outcome.error === null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (adding || !complete || unavailable) return;
    setAdding(true);
    setOutcome(null);
    let added = 0;
    try {
      for (const [index, item] of items.entries()) {
        await cart.add({ variant_id: choice(index), product_slug: item.product_slug, quantity: 1 });
        added += 1;
      }
      setOutcome({ added, error: null });
    } catch (error) {
      setOutcome({ added, error });
    } finally {
      setAdding(false);
    }
  }

  if (loading) {
    return (
      <p role="status" className="text-caption text-muted">
        {t("loading")}
      </p>
    );
  }
  if (failed) {
    return (
      <div className="flex flex-col gap-2">
        <p role="alert" className="text-caption text-danger">
          {errorMessage(errors, failed)}
        </p>
        <Button variant="outline" size="sm" onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      {items.map((item, index) => (
        <div key={`${index}-${item.variant_id}`} className="flex flex-col gap-1">
          <label htmlFor={`${id}-${index}`} className="text-caption font-medium">
            {t("sizeOf", { name: item.name })}
          </label>
          {options[index].length ? (
            <select
              id={`${id}-${index}`}
              value={choice(index)}
              disabled={adding || done}
              onChange={(event) => setChosen({ ...chosen, [index]: event.target.value })}
              className="h-9 border border-border bg-background px-2 text-small"
            >
              <option value="" disabled>
                {t("pickSize")}
              </option>
              {options[index].map((variant) => (
                <option key={variant.id} value={variant.id}>
                  {variant.size}
                </option>
              ))}
            </select>
          ) : (
            <p className="text-caption text-muted">{t("noSize")}</p>
          )}
        </div>
      ))}
      {unavailable ? (
        <p role="alert" className="text-caption text-danger">
          {errors("SET_UNAVAILABLE")}
        </p>
      ) : null}
      <div role="status" className="empty:hidden">
        {done ? <p className="text-caption text-success">{t("added")}</p> : null}
      </div>
      {outcome?.error ? (
        <p role="alert" className="text-caption text-danger">
          {outcome.added ? `${t("partly", { added: outcome.added, total: items.length })} ` : ""}
          {errorMessage(errors, outcome.error)}
        </p>
      ) : null}
      {done ? (
        <Link
          href="/cart"
          prefetch={false}
          onClick={onLeave}
          className="self-start text-caption underline underline-offset-4"
        >
          {t("viewCart")}
        </Link>
      ) : (
        <div className="grid grid-cols-2 gap-2">
          <Button variant="outline" size="sm" disabled={adding} onClick={onCancel}>
            {t("cancel")}
          </Button>
          <Button type="submit" size="sm" disabled={adding || !complete || unavailable}>
            {adding ? t("adding") : t("confirm")}
          </Button>
        </div>
      )}
    </form>
  );
}
