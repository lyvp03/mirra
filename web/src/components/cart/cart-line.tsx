"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Price } from "@/components/shop/price";
import { ProductPhoto } from "@/components/shop/product-photo";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";
import { productQuery, useCartActions } from "@/lib/cart/context";
import { isSelectable, LINE_MAX, type CartLine } from "@/lib/cart/schemas";
import { compareSizes } from "@/lib/catalog/format";
import { photoUrl, productHref } from "@/lib/chat/links";
import { cn } from "@/lib/utils";

import { QuantityStepper } from "./quantity-stepper";

type CartLineProps = {
  line: CartLine;
  /** The mini-cart's short form (S05); the cart screen's otherwise (S06). */
  compact?: boolean;
  /** S06: chosen for checkout. Lines that cannot be bought cannot be chosen. */
  selected?: boolean;
  onSelect?: (selected: boolean) => void;
  /** A link to the product is about to be followed. */
  onLeave?: () => void;
};

/** One line of the cart, changed in place. */
export function CartLineView({ line, compact = false, selected, onSelect, onLeave }: CartLineProps) {
  const t = useTranslations("cart");
  const errors = useTranslations("errors");
  const actions = useCartActions();
  const change = useMutation({
    mutationFn: (run: () => Promise<void>) => run(),
  });
  const busy = change.isPending;
  const name = line.product_name;
  const variant = t("variant", { color: line.color, size: line.size });
  const href = productHref(line.product_slug);
  const photo = line.thumbnail_url ? photoUrl(line.thumbnail_url) : null;

  const link = (content: ReactNode, className?: string) =>
    href ? (
      <Link href={href} prefetch={false} onClick={onLeave} className={className}>
        {content}
      </Link>
    ) : (
      <span className={className}>{content}</span>
    );

  const warning = !line.purchasable
    ? t("notSold")
    : line.in_stock
      ? null
      : line.available
        ? compact
          ? t("onlyShort", { count: line.available })
          : t("only", { count: line.available, variant })
        : t("soldOut");

  const price =
    line.unit_price === null ? null : (
      <Price
        price={(line.original_price ?? line.unit_price) * (compact ? 1 : line.quantity)}
        salePrice={line.unit_price * (compact ? 1 : line.quantity)}
        className={compact ? "font-medium" : "md:text-body"}
      />
    );

  return (
    <article
      aria-label={name}
      aria-busy={busy}
      className={cn(
        "flex gap-3 border-b border-border py-4",
        compact ? "items-start" : "items-start md:gap-4",
      )}
    >
      {onSelect ? (
        <input
          type="checkbox"
          aria-label={t("select", { name })}
          checked={Boolean(selected)}
          disabled={!isSelectable(line)}
          onChange={(event) => onSelect(event.target.checked)}
          className="mt-10 size-4 shrink-0 accent-foreground md:mt-16"
        />
      ) : null}
      {link(
        <span className="relative block aspect-product w-20 bg-image md:w-28">
          {photo ? <ProductPhoto src={photo} alt="" /> : null}
        </span>,
        "shrink-0",
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex items-start justify-between gap-3">
          {link(name, "min-w-0 text-small wrap-anywhere hover:underline md:text-body")}
          {!compact ? <div className="shrink-0 max-md:hidden">{price}</div> : null}
        </div>
        {compact ? price : <div className="md:hidden">{price}</div>}
        {compact || !line.purchasable ? (
          <p className="text-small text-muted">
            {compact ? t("variantLong", { color: line.color, size: line.size }) : variant}
          </p>
        ) : (
          <VariantSelect
            line={line}
            disabled={busy}
            onChange={(to) => change.mutate(() => actions.changeVariant(line, to))}
          />
        )}
        {warning ? <p className="text-small text-warning">{warning}</p> : null}
        <div className="mt-1 flex items-center gap-4">
          {line.purchasable ? (
            <QuantityControl
              line={line}
              compact={compact}
              disabled={busy}
              onChange={(quantity) => change.mutate(() => actions.set(line, quantity))}
            />
          ) : null}
          {compact ? (
            <button
              type="button"
              aria-label={t("removeOf", { name })}
              disabled={busy}
              onClick={() => change.mutate(() => actions.remove([line.variant_id]))}
              className="grid size-11 place-items-center md:size-9 hover:bg-surface disabled:opacity-40"
            >
              <Trash2 aria-hidden className="size-4" />
            </button>
          ) : (
            <button
              type="button"
              aria-label={t("removeOf", { name })}
              disabled={busy}
              onClick={() => change.mutate(() => actions.remove([line.variant_id]))}
              className="min-h-11 text-small underline md:min-h-9 underline-offset-4 disabled:opacity-40"
            >
              {t("remove")}
            </button>
          )}
        </div>
        {change.error ? (
          <p role="alert" className="text-small text-danger">
            {errorMessage(errors, change.error)}
          </p>
        ) : null}
      </div>
    </article>
  );
}

function QuantityControl({
  line,
  compact,
  disabled,
  onChange,
}: {
  line: CartLine;
  compact: boolean;
  disabled: boolean;
  onChange: (quantity: number) => void;
}) {
  const t = useTranslations("cart");
  // A line above the stock can only come down (plan C4 rule 4).
  const above = !line.in_stock;
  return (
    <QuantityStepper
      value={line.quantity}
      max={LINE_MAX}
      label={t("quantityOf", { name: line.product_name })}
      disabled={disabled}
      noIncrease={above}
      size={compact ? "sm" : "default"}
      onChange={onChange}
    />
  );
}

/** The colours and sizes of the product, to change the line in place (S06). */
function VariantSelect({
  line,
  disabled,
  onChange,
}: {
  line: CartLine;
  disabled: boolean;
  onChange: (variant: string) => void;
}) {
  const t = useTranslations("cart");
  const { coreApi } = useAuth();
  const product = useQuery(productQuery(coreApi, line.product_slug));
  const current = t("variant", { color: line.color, size: line.size });
  const variants = [...(product.data?.variants ?? [])].sort(
    (a, b) => a.color.localeCompare(b.color, "vi") || compareSizes(a.size, b.size),
  );
  if (variants.length < 2) return <p className="text-caption text-muted">{current}</p>;
  return (
    <select
      aria-label={t("changeVariant", { name: line.product_name })}
      value={line.variant_id}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value)}
      className="h-9 w-fit max-w-full border border-border bg-background px-2 text-small hover:border-muted"
    >
      {variants.map((variant) => {
        const label = t("variant", { color: variant.color, size: variant.size });
        const own = variant.id === line.variant_id;
        return (
          <option key={variant.id} value={variant.id} disabled={!own && !variant.in_stock}>
            {variant.in_stock || own ? label : t("variantSoldOut", { variant: label })}
          </option>
        );
      })}
    </select>
  );
}
