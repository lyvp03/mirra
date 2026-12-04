"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { OrderStatusBadge } from "@/components/orders/status-badge";
import { Banner } from "@/components/ui/banner";
import { ADMIN_KEY, useRefunds } from "@/lib/admin/api";
import { canRefund } from "@/lib/admin/forms";
import { REFUND_STATUSES, type RefundRow, type RefundStatus } from "@/lib/admin/schemas";
import { useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";
import { PAYMENT_TONE } from "@/lib/orders/status";

import { adminOrderHref } from "./orders-table";
import { RefundDialog } from "./refund-dialog";
import { DataTable, FilterTabs, ListState, PageHeader, Pagination, Td, Th } from "./table";

/** `/admin/refunds?status=&page=`. */
export function refundsHref(status: RefundStatus, page = 1): string {
  const query = new URLSearchParams();
  if (status !== "REFUND_REQUIRED") query.set("status", status);
  if (page > 1) query.set("page", String(page));
  const text = query.toString();
  return text ? `/admin/refunds?${text}` : "/admin/refunds";
}

/** UC23.2: the payments to pay back, and those paid back; Admin only (B5 3-4). */
export function RefundsScreen({ status, page }: { status: RefundStatus; page: number }) {
  const t = useTranslations("admin.refundsList");
  const a = useTranslations("admin");
  const o = useTranslations("orders");
  const date = useOrderDate();
  const { user } = useSession();
  const list = useRefunds(status, page);
  const client = useQueryClient();
  const [done, setDone] = useState<RefundRow | null>(null);

  if (!canRefund(user)) return <Banner tone="info">{a("adminOnly")}</Banner>;

  function refunded(row: RefundRow) {
    setDone(row);
    void client.invalidateQueries({ queryKey: ADMIN_KEY });
  }
  const tabs = REFUND_STATUSES.map((value) => ({ value, label: o(`payment.${value}`), href: refundsHref(value) }));
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <FilterTabs label={t("tabs")} tabs={tabs} current={status} />
      {done ? (
        <Banner tone="info">{t("done", { code: done.order_code })}</Banner>
      ) : null}
      <ListState
        pending={list.isPending}
        error={list.error}
        empty={list.data && list.data.items.length === 0 ? t(status === "REFUNDED" ? "emptyRefunded" : "empty") : null}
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
                <Th className="text-right">{t("columns.amount")}</Th>
                <Th>{t("columns.method")}</Th>
                <Th>{t("columns.status")}</Th>
                <Th>{status === "REFUNDED" ? t("columns.ref") : <span className="sr-only">{t("mark")}</span>}</Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((row) => (
                <tr key={row.payment_id} className="hover:bg-surface/60">
                  <Td className="font-medium whitespace-nowrap">
                    <Link href={adminOrderHref(row.order_id)} className="hover:underline">
                      {row.order_code}
                    </Link>
                    <span className="mt-1 block">
                      <OrderStatusBadge status={row.order_status} />
                    </span>
                  </Td>
                  <Td className="whitespace-nowrap text-muted">
                    {row.paid_at ? <time dateTime={row.paid_at}>{date(row.paid_at)}</time> : "—"}
                  </Td>
                  <Td>
                    <span className="block">{row.receiver_name}</span>
                    <span className="block text-caption text-muted">{row.email}</span>
                  </Td>
                  <Td className="text-right whitespace-nowrap">{formatVnd(row.amount)}</Td>
                  <Td>{o(`method.${row.method}`)}</Td>
                  <Td>
                    <span className={PAYMENT_TONE[row.status] === "warning" ? "text-warning" : "text-info"}>
                      {o(`payment.${row.status}`)}
                    </span>
                  </Td>
                  <Td className="text-right">
                    {row.status === "REFUND_REQUIRED" ? (
                      <RefundDialog
                        paymentId={row.payment_id}
                        code={row.order_code}
                        amount={row.amount}
                        label={t("markOf", { code: row.order_code })}
                        onDone={refunded}
                      />
                    ) : (
                      <span className="block text-left text-caption">
                        {row.refund_txn_ref}
                        {row.refunded_at ? (
                          <span className="block text-muted">{t("refundedAt", { date: date(row.refunded_at) })}</span>
                        ) : null}
                      </span>
                    )}
                  </Td>
                </tr>
              ))}
            </tbody>
          </DataTable>
          <Pagination
            page={list.data.page}
            pageSize={list.data.page_size}
            total={list.data.total}
            href={(next) => refundsHref(status, next)}
          />
        </>
      ) : null}
    </div>
  );
}
