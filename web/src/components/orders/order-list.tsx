"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

import { ProductPhoto } from "@/components/shop/product-photo";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";
import { photoUrl } from "@/lib/chat/links";
import { useOrderList } from "@/lib/orders/api";
import {
  ORDER_STATUSES,
  type OrderStatus,
  type OrderSummary,
  type PaymentMethod,
} from "@/lib/orders/schemas";
import { cn } from "@/lib/utils";

import { useOrderDate } from "./order-detail-view";
import { OrderStatusBadge, PaymentBadge } from "./status-badge";

/** `/account/orders?status=&page=`: the list of S17 for the tab and page in the address. */
export function listHref(status: OrderStatus | undefined, page = 1): string {
  const query = new URLSearchParams();
  if (status) query.set("status", status);
  if (page > 1) query.set("page", String(page));
  const text = query.toString();
  return text ? `/account/orders?${text}` : "/account/orders";
}

export const orderHref = (code: string) => `/account/orders/${encodeURIComponent(code)}`;
/** Screen S08: the VietQR payment of an order (plan C6 section 5). */
export const paymentHref = (code: string) => `/checkout/payment/${encodeURIComponent(code)}`;

/** A VietQR order still waiting for its money: S08 can take it (plan C6 rule 11). */
export function canPay(order: { status: OrderStatus; payment: { method: PaymentMethod } }): boolean {
  return order.status === "AWAITING_PAYMENT" && order.payment.method === "VIETQR";
}

/** Screen S17 (UC09.1): the Customer's orders, newest first, by status, page by page. */
export function OrderList({ status, page }: { status: OrderStatus | undefined; page: number }) {
  const t = useTranslations("orders");
  const errors = useTranslations("errors");
  const { user } = useSession();
  const list = useOrderList(status, page);
  if (!user) return null;

  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-title-mobile md:text-title">{t("title")}</h1>
      {user.role !== "CUSTOMER" ? (
        // Orders are a Customer's (B5 3-2); nothing is asked of core-api for Staff and Admin.
        <Banner tone="info">{t("customersOnly")}</Banner>
      ) : (
        <>
          <Tabs current={status} />
          {list.isPending ? (
            <p role="status" className="text-small text-muted">
              {t("loading")}
            </p>
          ) : null}
          {list.error ? (
            <div className="flex flex-col items-start gap-2">
              <Banner tone="danger">
                {t("loadFailed")} {errorMessage(errors, list.error)}
              </Banner>
              <Button variant="outline" size="sm" onClick={() => void list.refetch()}>
                {t("retry")}
              </Button>
            </div>
          ) : null}
          {list.data && !list.data.items.length ? (
            <div className="flex flex-col items-start gap-3">
              <p className="text-small text-muted">{status ? t("emptyFiltered") : t("empty")}</p>
              {status ? null : (
                <Button asChild variant="outline" size="sm">
                  <Link href="/products" prefetch={false}>
                    {t("browse")}
                  </Link>
                </Button>
              )}
            </div>
          ) : null}
          {list.data?.items.length ? (
            <ul aria-label={t("list")} aria-busy={list.isFetching} className="flex flex-col gap-3">
              {list.data.items.map((order) => (
                <li key={order.id}>
                  <OrderCard order={order} />
                </li>
              ))}
            </ul>
          ) : null}
          {list.data && pages > 1 ? (
            <nav aria-label={t("pagination")} className="flex items-center justify-between gap-3 text-small">
              <PageLink href={listHref(status, page - 1)} disabled={page <= 1}>
                {t("previous")}
              </PageLink>
              <span>{t("page", { page, total: pages })}</span>
              <PageLink href={listHref(status, page + 1)} disabled={page >= pages}>
                {t("next")}
              </PageLink>
            </nav>
          ) : null}
        </>
      )}
    </div>
  );
}

const TAB = "flex min-h-9 shrink-0 items-center border-b-2 px-3 text-small whitespace-nowrap";

function Tabs({ current }: { current: OrderStatus | undefined }) {
  const t = useTranslations("orders");
  const tabs: { status: OrderStatus | undefined; label: string }[] = [
    { status: undefined, label: t("all") },
    ...ORDER_STATUSES.map((status) => ({ status, label: t(`status.${status}`) })),
  ];
  return (
    <nav aria-label={t("tabs")} className="-mx-4 overflow-x-auto px-4 md:mx-0 md:px-0">
      <ul className="flex gap-1 border-b border-border">
        {tabs.map((tab) => {
          const active = tab.status === current;
          return (
            <li key={tab.status ?? "all"}>
              <Link
                href={listHref(tab.status)}
                aria-current={active ? "page" : undefined}
                className={cn(
                  TAB,
                  active
                    ? "border-foreground font-semibold"
                    : "border-transparent text-muted hover:text-foreground",
                )}
              >
                {tab.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function PageLink({
  href,
  disabled,
  children,
}: {
  href: string;
  disabled: boolean;
  children: string;
}) {
  if (disabled) {
    return (
      <span aria-disabled className="min-h-9 px-2 leading-9 text-muted opacity-50">
        {children}
      </span>
    );
  }
  return (
    <Link href={href} className="min-h-9 px-2 leading-9 underline underline-offset-4">
      {children}
    </Link>
  );
}

function OrderCard({ order }: { order: OrderSummary }) {
  const t = useTranslations("orders");
  const date = useOrderDate();
  const photo = order.thumbnail_url ? photoUrl(order.thumbnail_url) : null;
  const name = t("code", { code: order.code });
  return (
    <article aria-label={name} className="flex gap-3 border border-border p-3 md:gap-4 md:p-4">
      <span className="relative block aspect-product w-16 shrink-0 bg-image md:w-20">
        {photo ? <ProductPhoto src={photo} alt="" /> : null}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1.5 text-small">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h2 className="text-body font-semibold">{name}</h2>
          <OrderStatusBadge status={order.status} />
          <PaymentBadge method={order.payment.method} status={order.payment.status} />
        </div>
        <p className="text-caption text-muted">{t("placedAt", { date: date(order.created_at) })}</p>
        <p>
          {t("items", { count: order.item_count })} · {t("total")}{" "}
          <span className="font-semibold">{formatVnd(order.total)}</span>
        </p>
        {order.tracking_no ? (
          <p className="text-caption">{t("tracking", { number: order.tracking_no })}</p>
        ) : null}
        <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1">
          <Link
            href={orderHref(order.code)}
            aria-label={t("viewOf", { code: order.code })}
            className="underline underline-offset-4"
          >
            {t("view")}
          </Link>
          {canPay(order) ? (
            <Link
              href={paymentHref(order.code)}
              aria-label={t("payNowOf", { code: order.code })}
              className="font-medium underline underline-offset-4"
            >
              {t("payNow")}
            </Link>
          ) : null}
        </div>
      </div>
    </article>
  );
}
