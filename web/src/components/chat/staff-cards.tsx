"use client";

// The back office's cards of an answer (ADR 0043): the orders of `list_orders` and the variants of
// `low_stock` as tables whose rows open A02 and A05, with the total and a link to the full list.
// The assistant only says what stands out; the rows are here.
import { ClipboardList, PackageOpen } from "lucide-react";
import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { inventoryHref } from "@/components/admin/inventory";
import { adminOrdersHref } from "@/components/admin/orders-table";
import { OrderStatusBadge, Pill } from "@/components/orders/status-badge";
import { formatVnd } from "@/lib/catalog/format";
import type { OrdersCard, StockCard } from "@/lib/chat/schemas";
import type { OrderStatus } from "@/lib/orders/schemas";

const TH = "px-3 py-2 font-medium";
const TD = "px-3 py-2 align-top";

function Frame({
  title,
  icon,
  count,
  footer,
  children,
}: {
  title: string;
  icon: ReactNode;
  count: string;
  footer: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-label={title} className="shrink-0 overflow-hidden rounded-chat border border-border">
      <div className="flex items-center justify-between gap-3 border-b border-border px-3 py-2 text-caption text-muted">
        <span className="inline-flex items-center gap-1 font-semibold text-ai-dark">
          {icon}
          {title}
        </span>
        <span>{count}</span>
      </div>
      <div className="overflow-x-auto">{children}</div>
      <div className="flex items-center justify-between gap-3 border-t border-border px-3 py-2 text-caption text-muted">
        {footer}
      </div>
    </section>
  );
}

export function OrdersCardView({ card, onLeave }: { card: OrdersCard; onLeave: () => void }) {
  const t = useTranslations("chat.staffCards");
  const format = useFormatter();
  if (!card.items.length) return null;
  const all = adminOrdersHref({
    status: (card.status ?? undefined) as OrderStatus | undefined,
    q: card.q ?? undefined,
  });
  return (
    <Frame
      title={t("orders")}
      icon={<ClipboardList aria-hidden className="size-3.5" />}
      count={t("ordersCount", { count: card.total })}
      footer={
        <>
          <span>{t("shown", { shown: card.items.length, total: card.total })}</span>
          <Link href={all} onClick={onLeave} className="underline underline-offset-4">
            {t("viewAll")}
          </Link>
        </>
      }
    >
      <table className="w-full text-left text-small">
        <thead className="text-caption text-muted">
          <tr>
            <th className={TH}>{t("code")}</th>
            <th className={TH}>{t("customer")}</th>
            <th className={TH}>{t("status")}</th>
            <th className={TH}>{t("placed")}</th>
            <th className={`${TH} text-right`}>{t("total")}</th>
          </tr>
        </thead>
        <tbody>
          {card.items.map((order) => (
            <tr key={order.id} className="border-t border-border">
              <td className={TD}>
                <Link
                  href={`/admin/orders/${order.id}`}
                  onClick={onLeave}
                  className="font-medium underline underline-offset-4"
                >
                  {order.code}
                </Link>
              </td>
              <td className={TD}>
                <span className="block">{order.receiver_name}</span>
                <span className="block text-caption text-muted">
                  {order.receiver_phone}
                  {order.is_guest ? ` · ${t("guest")}` : ""}
                </span>
                {order.needs_call ? (
                  <span className="mt-1 inline-block">
                    <Pill tone="warning">{t("needsCall")}</Pill>
                  </span>
                ) : null}
              </td>
              <td className={TD}>
                <OrderStatusBadge status={order.status} />
              </td>
              <td className={`${TD} whitespace-nowrap text-muted`}>
                {format.dateTime(new Date(order.created_at), {
                  dateStyle: "short",
                  timeStyle: "short",
                })}
              </td>
              <td className={`${TD} text-right whitespace-nowrap`}>
                {formatVnd(order.total)}
                <span className="block text-caption text-muted">
                  {t("payment", { method: order.payment_method, items: order.item_count })}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Frame>
  );
}

export function StockCardView({ card, onLeave }: { card: StockCard; onLeave: () => void }) {
  const t = useTranslations("chat.staffCards");
  if (!card.items.length) return null;
  return (
    <Frame
      title={t("stock")}
      icon={<PackageOpen aria-hidden className="size-3.5" />}
      count={t("stockCount", { count: card.total })}
      footer={
        <>
          <span>{t("shown", { shown: card.items.length, total: card.total })}</span>
          <Link
            href={inventoryHref({ lowStock: true })}
            onClick={onLeave}
            className="underline underline-offset-4"
          >
            {t("viewAll")}
          </Link>
        </>
      }
    >
      <table className="w-full text-left text-small">
        <thead className="text-caption text-muted">
          <tr>
            <th className={TH}>{t("product")}</th>
            <th className={TH}>{t("variant")}</th>
            <th className={TH}>{t("sku")}</th>
            <th className={`${TH} text-right`}>{t("left")}</th>
          </tr>
        </thead>
        <tbody>
          {card.items.map((row) => (
            <tr key={row.variant_id} className="border-t border-border">
              <td className={TD}>
                <Link
                  href={`/admin/products/${row.product_id}`}
                  onClick={onLeave}
                  className="underline underline-offset-4"
                >
                  {row.product_name}
                </Link>
              </td>
              <td className={TD}>
                {row.color} · {row.size}
              </td>
              <td className={`${TD} text-muted`}>{row.sku}</td>
              <td className={`${TD} text-right font-medium ${row.stock === 0 ? "text-danger" : ""}`}>
                {row.stock}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Frame>
  );
}
