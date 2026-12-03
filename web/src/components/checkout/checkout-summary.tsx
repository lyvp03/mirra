"use client";

import { useTranslations } from "next-intl";
import { useRef } from "react";

import { ProductPhoto } from "@/components/shop/product-photo";
import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import type { CartLine } from "@/lib/cart/schemas";
import { formatVnd } from "@/lib/catalog/format";
import { photoUrl } from "@/lib/chat/links";
import type { Quote, QuoteProblem } from "@/lib/orders/schemas";
import { useBottomBar } from "@/lib/use-bottom-bar";

export type LineProblem =
  /** The quote says how many can still be bought (0: none). */
  | { kind: "quote"; problem: QuoteProblem }
  /** `POST /orders` refused this line (`OUT_OF_STOCK`) before the quote could say more. */
  | { kind: "refused" };

/** The lines of the order with what the quote says about each (UC07.1). */
export function CheckoutLines({
  lines,
  quote,
  problems,
  busy,
  onUpdate,
}: {
  lines: CartLine[];
  quote: Quote | undefined;
  problems: Map<string, LineProblem>;
  busy: boolean;
  /** "Cập nhật giỏ": lowers the line to `quantity`, or removes it at 0. */
  onUpdate: (line: CartLine, quantity: number) => void;
}) {
  const t = useTranslations("checkout");
  const priced = new Map(quote?.lines.map((line) => [line.variant_id, line]) ?? []);
  return (
    <section
      aria-labelledby="checkout-lines"
      className="flex flex-col gap-3 bg-surface p-4 text-small md:p-6"
    >
      <h2 id="checkout-lines" className="text-subtitle">
        {t("lines", { count: lines.reduce((sum, line) => sum + line.quantity, 0) })}
      </h2>
      <ul className="flex flex-col">
        {lines.map((line) => {
          const now = priced.get(line.variant_id);
          const unit = now?.unit_price ?? line.unit_price;
          const problem = problems.get(line.variant_id);
          const photo = line.thumbnail_url ? photoUrl(line.thumbnail_url) : null;
          const fix = problemOf(problem);
          return (
            <li key={line.variant_id}>
              <article
                aria-label={line.product_name}
                className="flex gap-3 border-b border-border py-3 last:border-b-0"
              >
                <span className="relative block aspect-product w-14 shrink-0 bg-image">
                  {photo ? <ProductPhoto src={photo} alt="" /> : null}
                </span>
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <div className="flex items-start justify-between gap-3">
                    <span className="min-w-0 wrap-anywhere">{line.product_name}</span>
                    {unit !== null ? (
                      <span className="shrink-0">{formatVnd(unit * line.quantity)}</span>
                    ) : null}
                  </div>
                  <span className="text-caption text-muted">
                    {t("line", { color: line.color, size: line.size, quantity: line.quantity })}
                  </span>
                  {fix ? (
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <p role="alert" className="text-caption text-warning">
                        {fix.key === "only"
                          ? t("problem.only", { count: fix.quantity })
                          : t(`problem.${fix.key}`)}
                      </p>
                      <button
                        type="button"
                        disabled={busy}
                        aria-label={t("updateCartOf", { name: line.product_name })}
                        onClick={() => onUpdate(line, fix.quantity)}
                        className="min-h-9 text-caption underline underline-offset-4 disabled:opacity-40"
                      >
                        {t("updateCart")}
                      </button>
                    </div>
                  ) : null}
                </div>
              </article>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** What to say about a line and the quantity "Cập nhật giỏ" sets (0 removes). */
function problemOf(
  problem: LineProblem | undefined,
): { key: "only" | "soldOut" | "notSold" | "refused"; quantity: number } | null {
  if (!problem) return null;
  if (problem.kind === "refused") return { key: "refused", quantity: 0 };
  const { code, available } = problem.problem;
  if (code === "OUT_OF_STOCK") {
    return available ? { key: "only", quantity: available } : { key: "soldOut", quantity: 0 };
  }
  return { key: "notSold", quantity: 0 };
}

/**
 * The amounts of the quote and "Đặt hàng". On a phone it is fixed to the bottom with the total
 * and the button only (M-Checkout); the chat button stands clear of it (`useBottomBar`).
 */
export function CheckoutSummary({
  quote,
  fallbackSubtotal,
  stale,
  quoteError,
  onRetryQuote,
  placing,
}: {
  quote: Quote | undefined;
  /** What the lines add up to before the first quote. */
  fallbackSubtotal: number;
  /** The quote shown is of an earlier state of the form. */
  stale: boolean;
  quoteError: unknown;
  onRetryQuote: () => void;
  placing: boolean;
}) {
  const t = useTranslations("checkout");
  const errors = useTranslations("errors");
  const bar = useRef<HTMLElement>(null);
  useBottomBar(bar);
  const shipping = quote?.shipping ?? null;
  const total = quote?.total ?? null;
  const unknown = t("unknown");
  return (
    <section
      ref={bar}
      aria-label={t("summary")}
      aria-busy={stale}
      className="flex flex-col gap-3 bg-surface p-4 text-small max-md:fixed max-md:inset-x-0 max-md:bottom-0 max-md:z-10 max-md:border-t max-md:border-border max-md:bg-background md:p-6"
    >
      {quoteError ? (
        <div role="alert" className="flex flex-col items-start gap-2 max-md:hidden">
          <p className="text-danger">
            {t("quoteFailed")} {errorMessage(errors, quoteError)}
          </p>
          <Button variant="outline" size="sm" onClick={onRetryQuote}>
            {t("retry")}
          </Button>
        </div>
      ) : null}
      <dl className="flex flex-col gap-2 max-md:hidden">
        <div className="flex items-baseline justify-between gap-3">
          <dt>{t("subtotal")}</dt>
          <dd>{formatVnd(quote?.subtotal ?? fallbackSubtotal)}</dd>
        </div>
        <div className="flex flex-col gap-0.5">
          <div className="flex items-baseline justify-between gap-3">
            <dt>{t("shippingFee")}</dt>
            <dd className={shipping ? undefined : "text-muted"}>
              {shipping === null ? unknown : shipping.free ? t("free") : formatVnd(shipping.fee)}
            </dd>
          </div>
          <p className="text-caption text-muted">
            {shipping === null
              ? t("feeHint")
              : t("distance", { km: Math.round(shipping.distance_km * 10) / 10 })}
          </p>
        </div>
        {shipping?.free ? <p className="text-caption text-success">{t("freeLine")}</p> : null}
      </dl>
      <div className="flex items-center justify-between gap-4 md:flex-col md:items-stretch md:gap-3">
        <div className="flex flex-col md:flex-row md:items-baseline md:justify-between md:border-t md:border-border md:pt-3">
          <span className="text-caption text-muted md:text-body md:text-foreground">
            {t("total")}
          </span>
          <span className="text-subtitle font-semibold">
            {total === null ? unknown : formatVnd(total)}
          </span>
        </div>
        <Button type="submit" disabled={placing} aria-busy={placing} className="md:w-full">
          {placing ? t("placing") : t("placeOrder")}
        </Button>
      </div>
      <p role="status" className="text-caption text-muted empty:hidden max-md:hidden">
        {stale ? t("quoting") : null}
      </p>
      <p className="text-caption text-muted max-md:hidden">{t("terms")}</p>
    </section>
  );
}
