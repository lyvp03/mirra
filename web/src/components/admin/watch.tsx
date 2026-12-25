"use client";

// What Staff and Admin keep an eye on, for the dashboard (ADR 0052) and the column beside the
// assistant (ADR 0042): orders to confirm, failed deliveries and variants running low. The same
// queries as A01 and A05, so a change made on any screen shows here at once.
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import {
  adminOrdersKey,
  inventoryKey,
  retry,
  useAdminApi,
  type OrderFilter,
  type StockFilter,
} from "@/lib/admin/api";
import { isStaff } from "@/lib/admin/forms";
import type { AdminOrderPage, StockPage } from "@/lib/admin/schemas";
import { useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";

import { inventoryHref } from "./inventory";

export const REFRESH_MS = 30_000;
const SHOWN = 5;
export const PENDING: OrderFilter = { status: "AWAITING_CONFIRMATION", page: 1 };
export const FAILED: OrderFilter = { status: "DELIVERY_FAILED", page: 1 };
const LOW: StockFilter = { lowStock: true, page: 1 };

/** What a box needs of a query. */
type Loaded<T> = { data?: T; isError: boolean };

export function useWatch() {
  const api = useAdminApi();
  const { user } = useSession();
  const live = { enabled: isStaff(user), retry, refetchInterval: REFRESH_MS } as const;
  const pending = useQuery({
    queryKey: adminOrdersKey(PENDING),
    queryFn: () => api.listOrders(PENDING),
    ...live,
  });
  const failed = useQuery({
    queryKey: adminOrdersKey(FAILED),
    queryFn: () => api.listOrders(FAILED),
    ...live,
  });
  const low = useQuery({
    queryKey: inventoryKey(LOW),
    queryFn: () => api.listInventory(LOW),
    ...live,
  });
  return { pending, failed, low };
}

export function Box({
  title,
  count,
  all,
  children,
}: {
  title: string;
  count?: string;
  all?: string;
  children: ReactNode;
}) {
  const t = useTranslations("admin.assistant");
  return (
    <section className="flex flex-col gap-2 border border-border bg-surface p-4">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-small font-semibold">{title}</h3>
        {count ? <span className="text-caption text-muted">{count}</span> : null}
      </div>
      {children}
      {all ? (
        <Link href={all} className="self-start text-caption underline underline-offset-4">
          {t("viewAll")}
        </Link>
      ) : null}
    </section>
  );
}

export function BoxState({ query }: { query: Loaded<unknown> }) {
  const t = useTranslations("admin.assistant");
  if (query.isError) {
    return (
      <p role="alert" className="text-caption text-danger">
        {t("failedLoad")}
      </p>
    );
  }
  return <p className="text-caption text-muted">{t("loading")}</p>;
}

export function OrdersBox({
  title,
  query,
  all,
}: {
  title: string;
  query: Loaded<AdminOrderPage>;
  all: string;
}) {
  const t = useTranslations("admin.assistant");
  const page = query.data;
  return (
    <Box title={title} count={page ? t("count", { count: page.total }) : undefined} all={all}>
      {!page ? (
        <BoxState query={query} />
      ) : page.items.length === 0 ? (
        <p className="text-caption text-muted">{t("empty")}</p>
      ) : (
        <ul className="flex flex-col gap-1">
          {page.items.slice(0, SHOWN).map((order) => (
            <li key={order.id}>
              <Link
                href={`/admin/orders/${order.id}`}
                className="flex justify-between gap-2 text-small hover:underline"
              >
                <span className="min-w-0 truncate">
                  <span className="font-medium">{order.code}</span> · {order.receiver_name}
                </span>
                <span className="shrink-0 text-muted">{formatVnd(order.total)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Box>
  );
}

export function StockBox({ query }: { query: Loaded<StockPage> }) {
  const t = useTranslations("admin.assistant");
  const page = query.data;
  return (
    <Box
      title={t("lowStock")}
      count={page ? t("stockCount", { count: page.total }) : undefined}
      all={inventoryHref({ lowStock: true })}
    >
      {!page ? (
        <BoxState query={query} />
      ) : page.items.length === 0 ? (
        <p className="text-caption text-muted">{t("empty")}</p>
      ) : (
        <ul className="flex flex-col gap-1">
          {page.items.slice(0, SHOWN).map((row) => (
            <li key={row.variant_id} className="text-small">
              <span className="font-medium">{row.product_name}</span>
              <span className="block text-caption text-muted">
                {t("stockLine", { color: row.color, size: row.size, stock: row.stock })}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Box>
  );
}
