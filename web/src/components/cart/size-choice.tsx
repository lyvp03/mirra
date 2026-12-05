"use client";

// A size for each item of a set, or of one garment, then every item into the cart: the outfit
// card's "Thêm cả set" (UC31 4a) and the try-on result's "Thêm vào giỏ" (plan C10 rule 10).
// The sizes are read from the product pages; the colour is the one shown.
import { useQueries } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";
import { productQuery, useCartActions } from "@/lib/cart/context";
import { compareSizes, sameColor } from "@/lib/catalog/format";
import type { ProductDetail } from "@/lib/catalog/schemas";

export type SizeChoiceItem = {
  /** The variant to start on, while it can be bought (the assistant's choice). */
  variant_id: string | null;
  product_slug: string;
  name: string;
  color: string;
};

/** The in-stock sizes of an item's colour, smallest first. */
function sizesOf(product: ProductDetail | undefined, item: SizeChoiceItem) {
  if (!product) return [];
  return product.variants
    .filter((variant) => sameColor(variant.color, item.color) && variant.in_stock)
    .sort((a, b) => compareSizes(a.size, b.size));
}

type Outcome = { added: number; error: unknown } | null;

export function SizeChoice({
  items,
  onCancel,
  onLeave,
}: {
  items: SizeChoiceItem[];
  onCancel: () => void;
  /** The cart is about to open. */
  onLeave?: () => void;
}) {
  const t = useTranslations("sizeChoice");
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
        {done ? (
          <p className="text-caption text-success">
            {items.length > 1 ? t("added") : t("addedOne")}
          </p>
        ) : null}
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
