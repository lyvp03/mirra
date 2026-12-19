"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { Button } from "@/components/ui/button";
import { useLedger, type LedgerFilter } from "@/lib/admin/api";
import type { LedgerRow } from "@/lib/admin/schemas";
import { cn } from "@/lib/utils";

import { adminOrderHref } from "./orders-table";
import { DataTable, ListState, PageHeader, Pagination, Td, Th } from "./table";

/** `/admin/inventory/ledger?variant_id=&from=&to=&page=`. */
export function ledgerHref({ variantId, from, to, page }: Partial<LedgerFilter>): string {
  const query = new URLSearchParams();
  if (variantId) query.set("variant_id", variantId);
  if (from) query.set("from", from);
  if (to) query.set("to", to);
  if (page && page > 1) query.set("page", String(page));
  const text = query.toString();
  return text ? `/admin/inventory/ledger?${text}` : "/admin/inventory/ledger";
}

const REASONS = ["RECEIVE", "ADJUST", "ORDER_PLACED", "ORDER_CANCELLED", "RETURNED"] as const;

/** Screen A06 (UC19.3): every change of stock, for one variant or all, between two dates. */
export function LedgerScreen({ filter }: { filter: LedgerFilter }) {
  const t = useTranslations("admin.ledgerList");
  const list = useLedger(filter);
  // An empty page names no SKU, and an id says nothing to a person.
  const sku = list.data?.items[0]?.sku;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")}>
        <DateForm filter={filter} />
      </PageHeader>
      {filter.variantId ? (
        <p className="flex flex-wrap items-center gap-3 text-small">
          <span>{sku ? t("variant", { sku }) : t("oneVariant")}</span>
          <Link href={ledgerHref({ from: filter.from, to: filter.to })} className="underline underline-offset-4">
            {t("all")}
          </Link>
        </p>
      ) : null}
      <ListState
        pending={list.isPending}
        error={list.error}
        empty={list.data && list.data.items.length === 0 ? t("empty") : null}
        onRetry={() => void list.refetch()}
      />
      {list.data?.items.length ? (
        <>
          <DataTable label={t("table")} busy={list.isFetching}>
            <thead>
              <tr>
                <Th>{t("columns.date")}</Th>
                <Th>{t("columns.sku")}</Th>
                <Th className="text-right">{t("columns.delta")}</Th>
                <Th>{t("columns.reason")}</Th>
                <Th>{t("columns.order")}</Th>
                <Th>{t("columns.actor")}</Th>
                <Th>{t("columns.note")}</Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((row) => (
                <LedgerLine key={row.id} row={row} />
              ))}
            </tbody>
          </DataTable>
          <Pagination
            page={list.data.page}
            pageSize={list.data.page_size}
            total={list.data.total}
            href={(page) => ledgerHref({ ...filter, page })}
          />
        </>
      ) : null}
    </div>
  );
}

function LedgerLine({ row }: { row: LedgerRow }) {
  const t = useTranslations("admin.ledgerList");
  const date = useOrderDate();
  const known = (REASONS as readonly string[]).includes(row.reason);
  return (
    <tr className="hover:bg-surface/60">
      <Td className="whitespace-nowrap text-muted">
        <time dateTime={row.created_at}>{date(row.created_at)}</time>
      </Td>
      <Td className="font-medium whitespace-nowrap">{row.sku}</Td>
      <Td className={cn("text-right font-semibold", row.delta < 0 ? "text-danger" : "text-success")}>
        {row.delta > 0 ? `+${row.delta}` : row.delta}
      </Td>
      <Td>{known ? t(`reason.${row.reason as (typeof REASONS)[number]}`) : row.reason}</Td>
      <Td className="whitespace-nowrap">
        {row.order_id && row.order_code ? (
          <Link href={adminOrderHref(row.order_id)} className="underline underline-offset-4">
            {row.order_code}
          </Link>
        ) : (
          "—"
        )}
      </Td>
      <Td>{row.actor ? row.actor.full_name : <span className="text-muted">{t("system")}</span>}</Td>
      <Td className="wrap-anywhere text-muted">{row.note ?? ""}</Td>
    </tr>
  );
}

function DateForm({ filter }: { filter: LedgerFilter }) {
  const t = useTranslations("admin.ledgerList");
  const router = useRouter();
  const id = useId();
  const [from, setFrom] = useState(filter.from ?? "");
  const [to, setTo] = useState(filter.to ?? "");
  function submit(event: FormEvent) {
    event.preventDefault();
    router.push(ledgerHref({ variantId: filter.variantId, from: from || undefined, to: to || undefined }));
  }
  const field = "h-9 border border-border bg-background px-3 text-small hover:border-muted";
  return (
    <form onSubmit={submit} className="flex items-end gap-2">
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-from`} className="text-caption font-medium">
          {t("from")}
        </label>
        <input id={`${id}-from`} type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} className={field} />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-to`} className="text-caption font-medium">
          {t("to")}
        </label>
        <input id={`${id}-to`} type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} className={field} />
      </div>
      <Button type="submit" size="sm" variant="outline">
        {t("filter")}
      </Button>
    </form>
  );
}
