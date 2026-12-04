"use client";

import { CircleCheck } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo } from "react";

import { Button } from "@/components/ui/button";
import { useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";
import { useOrder } from "@/lib/orders/api";
import type { OrderStatus, PaymentStatus } from "@/lib/orders/schemas";
import { parsePlaced, placedKey, tokenKey, useSessionItem } from "@/lib/orders/storage";

import { orderHref, paymentHref } from "./order-list";

/**
 * Screen S09: the order was placed (UC07). The answer of `POST /orders` was kept in this tab, so a
 * reload still shows it; opened elsewhere, the page points to the e-mail. A VietQR order is read
 * again: the kept answer says `UNPAID` even once S08 saw the payment (plan C6 section 5).
 */
export function OrderPlaced({ code }: { code: string }) {
  const t = useTranslations("orders.placed");
  const { status, user } = useSession();
  const raw = useSessionItem(placedKey(code));
  const token = useSessionItem(tokenKey(code));
  const placed = useMemo(() => parsePlaced(raw), [raw]);
  const customer = user?.role === "CUSTOMER";
  // A guest's link to S10 works with the token kept in this tab; a Customer's order is in the account.
  const href = customer ? orderHref(code) : `/orders/${encodeURIComponent(code)}`;

  // The fresh state of a VietQR order, asked with what this tab can ask with.
  const vietqr = placed?.payment.method === "VIETQR";
  const detail = useOrder(
    code,
    !vietqr || status === "restoring" ? undefined : customer ? null : (token ?? undefined),
  );
  const payment: { status: PaymentStatus; order: OrderStatus } | null = detail.data
    ? { status: detail.data.payment.status, order: detail.data.status }
    : placed
      ? { status: placed.payment.status, order: placed.order.status }
      : null;

  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col items-center gap-6 py-12 text-center md:py-16">
      <CircleCheck aria-hidden className="size-12 text-success" />
      <h1 className="text-title-mobile md:text-title">{t("title")}</h1>
      <dl className="flex w-full flex-col gap-2 bg-surface p-4 text-small md:p-6">
        <div className="flex items-baseline justify-between gap-3">
          <dt className="text-muted">{t("code")}</dt>
          <dd className="text-body font-semibold">{code}</dd>
        </div>
        {placed ? (
          <div className="flex items-baseline justify-between gap-3">
            <dt className="text-muted">{t("total")}</dt>
            <dd className="text-body font-semibold">{formatVnd(placed.order.total)}</dd>
          </div>
        ) : null}
      </dl>
      {placed?.payment.method === "COD" ? (
        <p className="text-small">{t("cod", { amount: formatVnd(placed.payment.amount) })}</p>
      ) : null}
      {placed && vietqr && payment ? (
        payment.status === "PAID" ? (
          <p className="text-small text-success">
            {t("vietqrPaid", { amount: formatVnd(placed.payment.amount) })}
          </p>
        ) : payment.order === "CANCELLED" ? (
          <p className="text-small text-muted">{t("vietqrCancelled")}</p>
        ) : payment.order === "AWAITING_PAYMENT" ? (
          <div className="flex flex-col items-center gap-3">
            <p className="text-small text-warning">{t("vietqrUnpaid")}</p>
            <Button asChild>
              <Link href={paymentHref(code)}>{t("payNow")}</Link>
            </Button>
          </div>
        ) : null
      ) : null}
      {placed ? null : <p className="text-small text-muted">{t("missing")}</p>}
      <p className="text-small text-muted">{t("emailHint")}</p>
      {status === "guest" ? <p className="text-small text-muted">{t("guestHint")}</p> : null}
      {status === "restoring" ? null : (
        <div className="flex flex-wrap justify-center gap-3">
          {customer || token || placed ? (
            <Button asChild>
              <Link href={href}>{customer ? t("myOrders") : t("viewOrder")}</Link>
            </Button>
          ) : null}
          <Button asChild variant="outline">
            <Link href="/products" prefetch={false}>
              {t("continue")}
            </Link>
          </Button>
        </div>
      )}
    </div>
  );
}
