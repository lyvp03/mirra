"use client";

import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { ReviewDialog } from "@/components/reviews/review-dialog";
import { Stars } from "@/components/reviews/stars";
import { ProductPhoto } from "@/components/shop/product-photo";
import { Button } from "@/components/ui/button";
import { addressLine } from "@/lib/account/forms";
import { formatVnd } from "@/lib/catalog/format";
import { photoUrl, productHref } from "@/lib/chat/links";
import type { OrderDetail, OrderItem } from "@/lib/orders/schemas";

import { canPay, paymentHref } from "./order-list";
import { OrderStatusBadge, PaymentBadge } from "./status-badge";

/** "14:20 10/11/2026" in the shop's time zone, in the user's language. */
export function useOrderDate(): (iso: string) => string {
  const format = useFormatter();
  return (iso) => format.dateTime(new Date(iso), { dateStyle: "short", timeStyle: "short" });
}

/**
 * One order as S18 and S10 show it (UC09.2): what happened to it, the items at their prices of
 * the day, the amounts, where it goes and how it is paid. `children` is the cancel area.
 */
export function OrderDetailView({
  detail,
  onReviewed,
  children,
}: {
  detail: OrderDetail;
  /**
   * S18 only (UC11.1): the lines of a delivered order offer "Đánh giá"; called once one is
   * written. S10 (a guest's order) leaves it out: guests cannot review (D11).
   */
  onReviewed?: () => void;
  children?: ReactNode;
}) {
  const t = useTranslations("orders");
  const date = useOrderDate();
  // Oldest first: a timeline reads downwards.
  const history = [...detail.history].sort((a, b) => a.created_at.localeCompare(b.created_at));
  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-title-mobile md:text-title">{t("code", { code: detail.code })}</h1>
          <OrderStatusBadge status={detail.status} />
          <PaymentBadge method={detail.payment.method} status={detail.payment.status} />
        </div>
        <p className="text-small text-muted">{t("placedAt", { date: date(detail.created_at) })}</p>
        {detail.tracking_no ? (
          <p className="text-small">{t("tracking", { number: detail.tracking_no })}</p>
        ) : null}
      </header>

      <div className="grid gap-6 md:grid-cols-[minmax(0,1fr)_20rem] md:items-start page-xl:gap-12">
        <div className="flex min-w-0 flex-col gap-6">
          <section aria-labelledby="order-items" className="flex flex-col gap-3">
            <h2 id="order-items" className="text-subtitle">
              {t("detail.products")}
            </h2>
            <ul className="flex flex-col">
              {detail.items.map((item) => (
                <li key={item.variant_id}>
                  <ItemRow
                    item={item}
                    review={
                      onReviewed && detail.status === "DELIVERED"
                        ? { code: detail.code, onDone: onReviewed }
                        : undefined
                    }
                  />
                </li>
              ))}
            </ul>
            <dl className="flex flex-col gap-2 text-small">
              <Amount label={t("detail.subtotal")}>{formatVnd(detail.subtotal)}</Amount>
              <Amount label={t("detail.shippingFee")}>
                {detail.shipping_fee === 0 ? t("detail.free") : formatVnd(detail.shipping_fee)}
              </Amount>
              <div className="flex items-baseline justify-between gap-3 border-t border-border pt-2">
                <dt className="text-body">{t("detail.total")}</dt>
                <dd className="text-subtitle font-semibold">{formatVnd(detail.total)}</dd>
              </div>
            </dl>
          </section>
          {children}
        </div>

        <aside className="flex flex-col gap-6 bg-surface p-4 text-small md:p-6">
          <section aria-labelledby="order-timeline" className="flex flex-col gap-3">
            <h2 id="order-timeline" className="text-subtitle">
              {t("detail.timeline")}
            </h2>
            <ol className="flex flex-col gap-3 border-l border-border pl-4">
              {history.map((row, index) => (
                <li key={`${row.created_at}-${row.status}`} className="relative flex flex-col">
                  <span
                    aria-hidden
                    className={
                      index === history.length - 1
                        ? "absolute top-1.5 -left-[1.3125rem] size-2.5 rounded-full bg-foreground"
                        : "absolute top-1.5 -left-[1.3125rem] size-2.5 rounded-full border border-border bg-background"
                    }
                  />
                  <span className="font-medium">{t(`status.${row.status}`)}</span>
                  <time dateTime={row.created_at} className="text-caption text-muted">
                    {date(row.created_at)}
                  </time>
                  {row.note ? (
                    <span className="text-caption text-muted">
                      {t("detail.note", { note: row.note })}
                    </span>
                  ) : null}
                </li>
              ))}
            </ol>
          </section>
          <section aria-labelledby="order-address" className="flex flex-col gap-1">
            <h2 id="order-address" className="text-subtitle">
              {t("detail.deliverTo")}
            </h2>
            <p>{t("detail.receiver", { name: detail.receiver_name, phone: detail.receiver_phone })}</p>
            <p className="text-muted wrap-anywhere">{addressLine(detail)}</p>
          </section>
          <section aria-labelledby="order-payment" className="flex flex-col gap-1">
            <h2 id="order-payment" className="text-subtitle">
              {t("detail.payment")}
            </h2>
            <p>
              {t("detail.paymentLine", {
                method: t(`method.${detail.payment.method}`),
                status: t(`payment.${detail.payment.status}`),
              })}
              {detail.payment.paid_at
                ? ` · ${t("detail.paidAt", { date: date(detail.payment.paid_at) })}`
                : null}
            </p>
            <p className="text-muted">{formatVnd(detail.payment.amount)}</p>
            {canPay(detail) ? (
              <Button asChild className="mt-2 w-full">
                <Link href={paymentHref(detail.code)}>{t("payNow")}</Link>
              </Button>
            ) : null}
          </section>
        </aside>
      </div>
    </div>
  );
}

function Amount({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-muted">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function ItemRow({
  item,
  review,
}: {
  item: OrderItem;
  review?: { code: string; onDone: () => void };
}) {
  const t = useTranslations("orders");
  const href = productHref(item.product_slug);
  const photo = item.thumbnail_url ? photoUrl(item.thumbnail_url) : null;
  const picture = (
    <span className="relative block aspect-product w-16 shrink-0 bg-image md:w-20">
      {photo ? <ProductPhoto src={photo} alt="" /> : null}
    </span>
  );
  return (
    <article aria-label={item.product_name} className="flex gap-3 border-b border-border py-3">
      {href ? (
        <Link href={href} prefetch={false} className="shrink-0">
          {picture}
        </Link>
      ) : (
        picture
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-1 text-small">
        {href ? (
          <Link href={href} prefetch={false} className="wrap-anywhere hover:underline">
            {item.product_name}
          </Link>
        ) : (
          <span className="wrap-anywhere">{item.product_name}</span>
        )}
        <span className="text-caption text-muted">
          {t("detail.line", { color: item.color, size: item.size, quantity: item.quantity })}
        </span>
        {item.review ? (
          <LineReview rating={item.review.rating} hidden={item.review.hidden} />
        ) : review ? (
          <div className="mt-1">
            <ReviewDialog code={review.code} item={item} onDone={review.onDone} />
          </div>
        ) : null}
      </div>
      <p className="shrink-0 text-small">{formatVnd(item.unit_price * item.quantity)}</p>
    </article>
  );
}

/** The buyer's own review of a line: its stars, and whether the shop hid it (UC11.2). */
function LineReview({ rating, hidden }: { rating: number; hidden: boolean }) {
  const t = useTranslations("reviews");
  return (
    <span className="flex flex-wrap items-center gap-2 text-caption">
      <Stars rating={rating} />
      <span>{t("yours", { rating })}</span>
      {hidden ? <span className="text-muted">{t("hiddenNote")}</span> : null}
    </span>
  );
}
