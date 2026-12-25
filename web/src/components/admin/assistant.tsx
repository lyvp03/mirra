"use client";

// The back office's assistant screen (ADR 0042): Mirra AI for Staff and Admin on a page of its
// own, wide enough to read order lists, beside a column that keeps watch on what they usually
// ask about. The column reads the same queries as A01, A05 and A10, so a status changed through
// the chat (its confirmation refreshes ADMIN_KEY) shows here at once; it also refreshes itself.
import { useFormatter, useTranslations } from "next-intl";
import { useEffect } from "react";

import { ChatPanel } from "@/components/chat/chat-panel";
import { addDays, vietnamToday } from "@/lib/admin/report-period";
import { useReport } from "@/lib/admin/reports";
import { useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";
import { useChat, useStaffChatAvailable } from "@/lib/chat/context";

import { adminOrdersHref } from "./orders-table";
import { Box, BoxState, FAILED, OrdersBox, PENDING, StockBox, useWatch } from "./watch";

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
  const { user } = useSession();
  const { pending, failed, low } = useWatch();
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
      <OrdersBox title={t("pending")} query={pending} all={adminOrdersHref(PENDING)} />
      <OrdersBox title={t("failed")} query={failed} all={adminOrdersHref(FAILED)} />
      <StockBox query={low} />
      {user?.role === "ADMIN" ? <Sales /> : null}
    </aside>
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
        <BoxState query={query} />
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
