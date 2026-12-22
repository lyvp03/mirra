"use client";

// The back office's assistant screen (ADR 0042): Mirra AI for Staff and Admin on a page of its
// own, wide enough to read order lists, beside a column that keeps watch on what they usually
// ask about. The column reads the same queries as A01, A05 and A10, so a status changed through
// the chat (its confirmation refreshes ADMIN_KEY) shows here at once; it also refreshes itself.
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, type ReactNode } from "react";

import { ChatPanel } from "@/components/chat/chat-panel";
import {
  adminOrdersKey,
  inventoryKey,
  retry,
  useAdminApi,
  type OrderFilter,
  type StockFilter,
} from "@/lib/admin/api";
import { addDays, vietnamToday } from "@/lib/admin/report-period";
import { useReport } from "@/lib/admin/reports";
import type { AdminOrderPage, StockPage } from "@/lib/admin/schemas";
import { useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";
import { useChat, useStaffChatAvailable } from "@/lib/chat/context";

import { inventoryHref } from "./inventory";
import { adminOrdersHref } from "./orders-table";

const REFRESH_MS = 30_000;
const SHOWN = 5;
const PENDING: OrderFilter = { status: "AWAITING_CONFIRMATION", page: 1 };
const FAILED: OrderFilter = { status: "DELIVERY_FAILED", page: 1 };
const LOW: StockFilter = { lowStock: true, page: 1 };

/** What a box needs of a query. */
type Loaded<T> = { data?: T; isError: boolean };

export function AssistantScreen() {
  const t = useTranslations("admin.assistant");
  const available = useStaffChatAvailable();
  const chat = useChat();

  // The page is the chat's place: it is open while the page is shown.
  useEffect(() => {
    if (!available) return;
    chat.open(null);
    return () => chat.close();
  }, [available, chat]);

  return (
    <div className="grid h-[calc(100dvh-4rem)] min-h-120 grid-cols-[minmax(0,1fr)_20rem] gap-6">
      <section className="flex min-h-0 flex-col border border-border bg-background">
        {available ? (
          <ChatPanel page={null} onLeave={() => {}} embedded />
        ) : (
          <p role="status" className="p-4 text-small text-muted">
            {t("loading")}
          </p>
        )}
      </section>
      <Watch />
    </div>
  );
}

function Watch() {
  const t = useTranslations("admin.assistant");
  const format = useFormatter();
  const api = useAdminApi();
  const { user } = useSession();
  const staff = user?.role === "STAFF" || user?.role === "ADMIN";
  const live = { enabled: staff, retry, refetchInterval: REFRESH_MS } as const;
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
  const updated = Math.max(pending.dataUpdatedAt, failed.dataUpdatedAt, low.dataUpdatedAt);

  return (
    <aside aria-labelledby="assistant-watch" className="flex min-h-0 flex-col gap-4 overflow-y-auto">
      <div>
        <h2 id="assistant-watch" className="text-subtitle">
          {t("watch")}
        </h2>
        {updated ? (
          <p className="text-caption text-muted">
            {t("updated", { time: format.dateTime(new Date(updated), { timeStyle: "short" }) })}
          </p>
        ) : null}
      </div>
      <Orders title={t("pending")} query={pending} all={adminOrdersHref(PENDING)} />
      <Orders title={t("failed")} query={failed} all={adminOrdersHref(FAILED)} />
      <Stock query={low} />
      {user?.role === "ADMIN" ? <Sales /> : null}
    </aside>
  );
}

function Box({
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

function State({ query }: { query: Loaded<unknown> }) {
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

function Orders({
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
        <State query={query} />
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

function Stock({ query }: { query: Loaded<StockPage> }) {
  const t = useTranslations("admin.assistant");
  const page = query.data;
  return (
    <Box
      title={t("lowStock")}
      count={page ? t("stockCount", { count: page.total }) : undefined}
      all={inventoryHref({ lowStock: true })}
    >
      {!page ? (
        <State query={query} />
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

function Sales() {
  const t = useTranslations("admin.assistant");
  const today = vietnamToday();
  const query = useReport(addDays(today, -6), today);
  const report = query.data;
  return (
    <Box title={t("sales")}>
      {!report ? (
        <State query={query} />
      ) : (
        <>
          <p className="text-subtitle font-semibold">{formatVnd(report.revenue)}</p>
          <p className="text-caption text-muted">{t("revenue")}</p>
          <p className="text-caption">
            {t("orderCount", { count: report.order_count, delivered: report.delivered_count })}
          </p>
        </>
      )}
    </Box>
  );
}
