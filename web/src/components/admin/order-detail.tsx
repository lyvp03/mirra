"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { OrderStatusBadge, PaymentBadge } from "@/components/orders/status-badge";
import { ProductPhoto } from "@/components/shop/product-photo";
import { Banner } from "@/components/ui/banner";
import { ADMIN_KEY, adminOrderKey, useAdminOrder } from "@/lib/admin/api";
import { canRefund } from "@/lib/admin/forms";
import type { AdminOrderDetail } from "@/lib/admin/schemas";
import { addressLine } from "@/lib/account/forms";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";
import { photoUrl } from "@/lib/chat/links";
import type { OrderItem } from "@/lib/orders/schemas";

import { OrderActions } from "./order-actions";
import { RefundDialog } from "./refund-dialog";

/** Screen A02 (UC20.2–20.5, UC23): one order and what the staff may do with it. */
export function OrderDetailScreen({ id }: { id: string }) {
  const t = useTranslations("admin.order");
  const a = useTranslations("admin");
  const errors = useTranslations("errors");
  const order = useAdminOrder(id);
  const client = useQueryClient();
  // What the last action ended with: done, or refused because the state had moved on.
  const [outcome, setOutcome] = useState<{ done: true } | { refused: ApiError } | null>(null);

  function changed(next: AdminOrderDetail) {
    client.setQueryData(adminOrderKey(id), next);
    void client.invalidateQueries({ queryKey: ADMIN_KEY, predicate: (q) => q.queryKey[1] !== "order" });
    setOutcome({ done: true });
  }
  function refused(error: ApiError) {
    setOutcome({ refused: error });
    void order.refetch();
  }

  if (order.isPending) {
    return (
      <p role="status" className="text-small text-muted">
        {a("loading")}
      </p>
    );
  }
  if (order.error) {
    const missing = order.error instanceof ApiError && order.error.status === 404;
    return (
      <div className="flex flex-col items-start gap-4">
        <Banner tone={missing ? "info" : "danger"}>
          {missing ? t("notFound") : errorMessage(errors, order.error)}
        </Banner>
        <Link href="/admin/orders" className="text-small underline underline-offset-4">
          {t("back")}
        </Link>
      </div>
    );
  }
  const detail = order.data;
  if (!detail) return null; // never: a settled query without an error has its data
  return (
    <div className="flex flex-col gap-6">
      <Link href="/admin/orders" className="self-start text-small underline underline-offset-4">
        {t("back")}
      </Link>
      <Header detail={detail} />
      {outcome && "done" in outcome ? <Banner tone="info">{t("updated")}</Banner> : null}
      {outcome && "refused" in outcome ? (
        <Banner tone="danger">{errorMessage(errors, outcome.refused)}</Banner>
      ) : null}
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start">
        <div className="flex min-w-0 flex-col gap-8">
          <Items detail={detail} />
          <OrderActions detail={detail} onChanged={changed} onRefused={refused} />
        </div>
        <aside className="flex flex-col gap-6 bg-surface p-6 text-small">
          <Customer detail={detail} />
          <Address detail={detail} />
          <Payment detail={detail} onRefunded={() => void order.refetch()} />
          <Timeline detail={detail} />
        </aside>
      </div>
    </div>
  );
}

function Header({ detail }: { detail: AdminOrderDetail }) {
  const t = useTranslations("admin.order");
  const date = useOrderDate();
  return (
    <header className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-title">{t("title", { code: detail.code })}</h1>
        <OrderStatusBadge status={detail.status} />
        <PaymentBadge method={detail.payment.method} status={detail.payment.status} />
      </div>
      <p className="text-small text-muted">{t("placedAt", { date: date(detail.created_at) })}</p>
      {detail.tracking_no ? <p className="text-small">{t("tracking", { number: detail.tracking_no })}</p> : null}
    </header>
  );
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-1">
      <h2 id={id} className="text-subtitle">
        {title}
      </h2>
      {children}
    </section>
  );
}

function Items({ detail }: { detail: AdminOrderDetail }) {
  const t = useTranslations("admin.order");
  return (
    <Section id="order-items" title={t("items")}>
      <ul className="flex flex-col">
        {detail.items.map((item) => (
          <li key={item.variant_id}>
            <ItemRow item={item} />
          </li>
        ))}
      </ul>
      <dl className="mt-3 flex flex-col gap-2 text-small">
        <div className="flex items-baseline justify-between gap-3">
          <dt className="text-muted">{t("subtotal")}</dt>
          <dd>{formatVnd(detail.subtotal)}</dd>
        </div>
        <div className="flex items-baseline justify-between gap-3">
          <dt className="text-muted">{t("shippingFee")}</dt>
          <dd>{detail.shipping_fee === 0 ? t("free") : formatVnd(detail.shipping_fee)}</dd>
        </div>
        <div className="flex items-baseline justify-between gap-3 border-t border-border pt-2">
          <dt className="text-body">{t("total")}</dt>
          <dd className="text-subtitle font-semibold">{formatVnd(detail.total)}</dd>
        </div>
      </dl>
    </Section>
  );
}

function ItemRow({ item }: { item: OrderItem }) {
  const t = useTranslations("admin.order");
  const photo = item.thumbnail_url ? photoUrl(item.thumbnail_url) : null;
  return (
    <article aria-label={item.product_name} className="flex gap-3 border-b border-border py-3">
      <span className="relative block aspect-product w-16 shrink-0 bg-image">
        {photo ? <ProductPhoto src={photo} alt="" /> : null}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1 text-small">
        <span className="wrap-anywhere">{item.product_name}</span>
        <span className="text-caption text-muted">
          {t("line", { color: item.color, size: item.size, quantity: item.quantity })}
        </span>
      </div>
      <p className="shrink-0 text-small">{formatVnd(item.unit_price * item.quantity)}</p>
    </article>
  );
}

function Customer({ detail }: { detail: AdminOrderDetail }) {
  const t = useTranslations("admin");
  return (
    <Section id="order-customer" title={t("order.customer")}>
      <p>{t("order.receiver", { name: detail.receiver_name, phone: detail.receiver_phone })}</p>
      <p className="wrap-anywhere text-muted">{detail.email}</p>
      <p className="text-muted">{detail.is_guest ? t("guest") : t("member")}</p>
      {detail.phone_call_checked ? <p className="text-success">{t("order.phoneChecked")}</p> : null}
    </Section>
  );
}

function Address({ detail }: { detail: AdminOrderDetail }) {
  const t = useTranslations("admin.order");
  return (
    <Section id="order-address" title={t("address")}>
      <p className="wrap-anywhere text-muted">{addressLine(detail)}</p>
    </Section>
  );
}

function Payment({ detail, onRefunded }: { detail: AdminOrderDetail; onRefunded: () => void }) {
  const t = useTranslations("admin.order");
  const o = useTranslations("orders");
  const date = useOrderDate();
  const { user } = useSession();
  const { payment } = detail;
  return (
    <Section id="order-payment" title={t("payment")}>
      <p>{t("paymentLine", { method: o(`method.${payment.method}`), status: o(`payment.${payment.status}`) })}</p>
      <p className="text-muted">{t("amount", { amount: formatVnd(payment.amount) })}</p>
      {payment.paid_at ? <p className="text-muted">{t("paidAt", { date: date(payment.paid_at) })}</p> : null}
      {payment.gateway_ref ? <p className="wrap-anywhere text-muted">{t("gatewayRef", { ref: payment.gateway_ref })}</p> : null}
      {payment.txn_id ? <p className="wrap-anywhere text-muted">{t("txnId", { id: payment.txn_id })}</p> : null}
      {payment.refund_txn_ref ? <p className="wrap-anywhere text-muted">{t("refundRef", { ref: payment.refund_txn_ref })}</p> : null}
      {payment.refunded_at ? <p className="text-muted">{t("refundedAt", { date: date(payment.refunded_at) })}</p> : null}
      {payment.status === "REFUND_REQUIRED" ? (
        canRefund(user) ? (
          <div className="mt-2 flex flex-col gap-2 border border-border bg-background p-3">
            <p className="font-medium">{t("refundCard")}</p>
            <RefundDialog paymentId={payment.id} code={detail.code} amount={payment.amount} onDone={onRefunded} />
          </div>
        ) : (
          <p className="text-muted">{t("refundHint")}</p>
        )
      ) : null}
    </Section>
  );
}

function Timeline({ detail }: { detail: AdminOrderDetail }) {
  const t = useTranslations("admin.order");
  const statuses = useTranslations("orders.status");
  const date = useOrderDate();
  // Oldest first: a timeline reads downwards.
  const history = [...detail.history].sort((a, b) => a.created_at.localeCompare(b.created_at));
  return (
    <Section id="order-timeline" title={t("timeline")}>
      <ol className="mt-2 flex flex-col gap-3 border-l border-border pl-4">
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
            <span className="font-medium">{statuses(row.status)}</span>
            <span className="text-caption text-muted">
              <time dateTime={row.created_at}>{date(row.created_at)}</time>
              {row.actor ? ` · ${t("by", { actor: row.actor.full_name })}` : null}
            </span>
            {row.note ? <span className="text-caption text-muted">{t("note", { note: row.note })}</span> : null}
          </li>
        ))}
      </ol>
    </Section>
  );
}
