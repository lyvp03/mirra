"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { OrderStatusBadge, PaymentBadge } from "@/components/orders/status-badge";
import { useOrderDate } from "@/components/orders/order-detail-view";
import { Button } from "@/components/ui/button";
import { useAdminOrders, type OrderFilter } from "@/lib/admin/api";
import type { AdminOrderSummary } from "@/lib/admin/schemas";
import { formatVnd } from "@/lib/catalog/format";
import {
  ORDER_STATUSES,
  PAYMENT_METHODS,
  PAYMENT_STATUSES,
  type OrderStatus,
  type PaymentMethod,
  type PaymentStatus,
} from "@/lib/orders/schemas";

import { DataTable, FilterTabs, ListState, PageHeader, Pagination, Td, Th } from "./table";

/** `/admin/orders?status=&payment_status=&payment_method=&from=&to=&q=&page=`: every filter lives
 * in the address. */
export function adminOrdersHref(filter: Partial<OrderFilter>): string {
  const { status, paymentStatus, paymentMethod, from, to, q, page } = filter;
  const query = new URLSearchParams();
  if (status) query.set("status", status);
  if (paymentStatus) query.set("payment_status", paymentStatus);
  if (paymentMethod) query.set("payment_method", paymentMethod);
  if (from) query.set("from", from);
  if (to) query.set("to", to);
  if (q) query.set("q", q);
  if (page && page > 1) query.set("page", String(page));
  const text = query.toString();
  return text ? `/admin/orders?${text}` : "/admin/orders";
}

export const adminOrderHref = (id: string) => `/admin/orders/${encodeURIComponent(id)}`;

/** Screen A01 (UC20.1): every order, newest first, by status, payment, day and search. */
export function OrdersTable({ filter }: { filter: OrderFilter }) {
  const t = useTranslations("admin.ordersList");
  const statuses = useTranslations("orders.status");
  const list = useAdminOrders(filter);
  const filtered = adminOrdersHref({ ...filter, page: 1 }) !== adminOrdersHref({});
  const tabs: { value: OrderStatus | undefined; label: string; href: string }[] = [
    { value: undefined, label: t("all"), href: adminOrdersHref({ ...filter, status: undefined, page: 1 }) },
    ...ORDER_STATUSES.map((status) => ({
      value: status,
      label: statuses(status),
      href: adminOrdersHref({ ...filter, status, page: 1 }),
    })),
  ];
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")}>
        <SearchForm filter={filter} />
      </PageHeader>
      <FilterTabs label={t("tabs")} tabs={tabs} current={filter.status} />
      <PaymentFilters
        key={adminOrdersHref({ ...filter, status: undefined, q: undefined, page: 1 })}
        filter={filter}
      />
      {filter.q ? <p className="text-small text-muted">{t("searching", { q: filter.q })}</p> : null}
      <ListState
        pending={list.isPending}
        error={list.error}
        empty={list.data && list.data.items.length === 0 ? t(filtered ? "emptyFiltered" : "empty") : null}
        onRetry={() => void list.refetch()}
      />
      {list.data?.items.length ? (
        <>
          <DataTable label={t("table")} busy={list.isFetching}>
            <thead>
              <tr>
                <Th>{t("columns.code")}</Th>
                <Th>{t("columns.date")}</Th>
                <Th>{t("columns.customer")}</Th>
                <Th className="text-right">{t("columns.total")}</Th>
                <Th>{t("columns.payment")}</Th>
                <Th>{t("columns.status")}</Th>
                <Th>
                  <span className="sr-only">{t("open")}</span>
                </Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((order) => (
                <OrderRow key={order.id} order={order} />
              ))}
            </tbody>
          </DataTable>
          <Pagination
            page={list.data.page}
            pageSize={list.data.page_size}
            total={list.data.total}
            href={(page) => adminOrdersHref({ ...filter, page })}
          />
        </>
      ) : null}
    </div>
  );
}

function OrderRow({ order }: { order: AdminOrderSummary }) {
  const t = useTranslations("admin");
  const date = useOrderDate();
  return (
    <tr className="hover:bg-surface/60">
      <Td className="font-medium whitespace-nowrap">
        <Link href={adminOrderHref(order.id)} className="hover:underline">
          {order.code}
        </Link>
      </Td>
      <Td className="whitespace-nowrap text-muted">
        <time dateTime={order.created_at}>{date(order.created_at)}</time>
      </Td>
      <Td>
        <span className="block">{order.receiver_name}</span>
        <span className="block text-caption text-muted">
          {order.receiver_phone} · {order.email}
          {order.is_guest ? ` · ${t("guest")}` : ""}
        </span>
      </Td>
      <Td className="text-right whitespace-nowrap">{formatVnd(order.total)}</Td>
      <Td>
        <PaymentBadge method={order.payment.method} status={order.payment.status} />
      </Td>
      <Td>
        <OrderStatusBadge status={order.status} />
      </Td>
      <Td className="text-right">
        <Link
          href={adminOrderHref(order.id)}
          aria-label={t("ordersList.openOf", { code: order.code })}
          className="inline-block py-1.5 underline underline-offset-4"
        >
          {t("ordersList.open")}
        </Link>
      </Td>
    </tr>
  );
}

/** How an order is paid, whether it is, and the days it was placed on; back to page 1. */
function PaymentFilters({ filter }: { filter: OrderFilter }) {
  const t = useTranslations("admin.ordersList");
  const o = useTranslations("orders");
  const router = useRouter();
  const id = useId();
  const [status, setStatus] = useState<PaymentStatus | "">(filter.paymentStatus ?? "");
  const [method, setMethod] = useState<PaymentMethod | "">(filter.paymentMethod ?? "");
  const [from, setFrom] = useState(filter.from ?? "");
  const [to, setTo] = useState(filter.to ?? "");
  const none = { paymentStatus: undefined, paymentMethod: undefined, from: undefined, to: undefined, page: 1 };
  function submit(event: FormEvent) {
    event.preventDefault();
    router.push(
      adminOrdersHref({
        ...filter,
        paymentStatus: status || undefined,
        paymentMethod: method || undefined,
        from: from || undefined,
        to: to || undefined,
        page: 1,
      }),
    );
  }
  const field = "h-9 border border-border bg-background px-2 text-small hover:border-muted";
  const label = "text-caption font-medium";
  return (
    <form onSubmit={submit} aria-label={t("filters")} className="flex flex-wrap items-end gap-3">
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-status`} className={label}>
          {t("paymentStatus")}
        </label>
        <select
          id={`${id}-status`}
          value={status}
          onChange={(event) => setStatus(event.target.value as PaymentStatus | "")}
          className={field}
        >
          <option value="">{t("all")}</option>
          {PAYMENT_STATUSES.map((value) => (
            <option key={value} value={value}>
              {o(`payment.${value}`)}
            </option>
          ))}
        </select>
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-method`} className={label}>
          {t("paymentMethod")}
        </label>
        <select
          id={`${id}-method`}
          value={method}
          onChange={(event) => setMethod(event.target.value as PaymentMethod | "")}
          className={field}
        >
          <option value="">{t("all")}</option>
          {PAYMENT_METHODS.map((value) => (
            <option key={value} value={value}>
              {o(`method.${value}`)}
            </option>
          ))}
        </select>
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-from`} className={label}>
          {t("from")}
        </label>
        <input
          id={`${id}-from`}
          type="date"
          value={from}
          max={to || undefined}
          onChange={(event) => setFrom(event.target.value)}
          className={field}
        />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-to`} className={label}>
          {t("to")}
        </label>
        <input
          id={`${id}-to`}
          type="date"
          value={to}
          min={from || undefined}
          onChange={(event) => setTo(event.target.value)}
          className={field}
        />
      </div>
      <Button type="submit" size="sm" variant="outline">
        {t("filter")}
      </Button>
      {filter.paymentStatus || filter.paymentMethod || filter.from || filter.to ? (
        <Button asChild size="sm" variant="ghost">
          <Link href={adminOrdersHref({ ...filter, ...none })}>{t("clearFilters")}</Link>
        </Button>
      ) : null}
    </form>
  );
}

/** The search box: code, phone or e-mail; submitting changes the address, back to page 1. */
function SearchForm({ filter }: { filter: OrderFilter }) {
  const t = useTranslations("admin.ordersList");
  const router = useRouter();
  const id = useId();
  const [q, setQ] = useState(filter.q ?? "");
  function submit(event: FormEvent) {
    event.preventDefault();
    router.push(adminOrdersHref({ ...filter, q: q.trim() || undefined, page: 1 }));
  }
  return (
    <form role="search" onSubmit={submit} className="flex items-end gap-2">
      <div className="flex flex-col gap-1">
        <label htmlFor={id} className="text-caption font-medium">
          {t("search")}
        </label>
        <input
          id={id}
          type="search"
          value={q}
          placeholder={t("searchHint")}
          onChange={(event) => setQ(event.target.value)}
          className="h-9 w-72 border border-border bg-background px-3 text-small hover:border-muted"
        />
      </div>
      <Button type="submit" size="sm" variant="outline">
        {t("searchButton")}
      </Button>
      {filter.q ? (
        <Button asChild size="sm" variant="ghost">
          <Link href={adminOrdersHref({ ...filter, q: undefined, page: 1 })} onClick={() => setQ("")}>
            {t("clear")}
          </Link>
        </Button>
      ) : null}
    </form>
  );
}
