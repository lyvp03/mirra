"use client";

// The first screen of the back office (ADR 0052): what waits for someone, and for the Admin how
// the shop sells. Staff get the first part only, with the newest rows, because core keeps the
// reports for the Admin (B5 3-4). No endpoint of its own: the counts are the totals of the lists
// A01, A05 and the refunds, the sales are A10's summary, where revenue is delivered orders by the
// day they were placed (UC26).
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ClipboardList, PackageX, Shirt, Undo2, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { lazy, Suspense, type ReactNode } from "react";

import { refundsKey, retry, useAdminApi } from "@/lib/admin/api";
import {
  change,
  DASHBOARD_PERIODS,
  dashboardHref,
  periodRange,
  previousRange,
  type DashboardPeriod,
  type DayRange,
} from "@/lib/admin/dashboard-period";
import { canRefund } from "@/lib/admin/forms";
import { groupOrders, type OrderGroup } from "@/lib/admin/order-groups";
import { reportsHref, vietnamToday } from "@/lib/admin/report-period";
import type { ReportSummary } from "@/lib/admin/report-schemas";
import { fetchReport, reportKey } from "@/lib/admin/reports";
import { useAuth, useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";
import { cn } from "@/lib/utils";

import type { DayRow, PartRow, ProductRow } from "./dashboard-charts";
import { inventoryHref } from "./inventory";
import { adminOrdersHref } from "./orders-table";
import { productHref } from "./products-table";
import { refundsHref } from "./refunds";
import { DataTable, FilterTabs, ListState, PageHeader, StatCard, Td, Th } from "./table";
import { FAILED, OrdersBox, PENDING, REFRESH_MS, StockBox, useWatch } from "./watch";

const RevenueChart = lazy(() => import("./dashboard-charts").then((m) => ({ default: m.RevenueChart })));
const StatusDonut = lazy(() => import("./dashboard-charts").then((m) => ({ default: m.StatusDonut })));
const TopProductsChart = lazy(() => import("./dashboard-charts").then((m) => ({ default: m.TopProductsChart })));

const TOP = 5;
const SWATCH: Record<OrderGroup, string> = {
  processing: "bg-chart-processing",
  shipping: "bg-chart-shipping",
  delivered: "bg-chart-delivered",
  failed: "bg-chart-failed",
  cancelled: "bg-chart-cancelled",
};

export function DashboardScreen({ period }: { period: DashboardPeriod }) {
  const t = useTranslations("admin.dashboard");
  const { user } = useSession();
  const admin = user?.role === "ADMIN";
  return (
    <div className="flex flex-col gap-8">
      <PageHeader title={t("title")} subtitle={t(admin ? "subtitle" : "subtitleStaff")} />
      <Work />
      {admin ? <Sales period={period} /> : null}
    </div>
  );
}

// ------------------------------------------------------------------------------ what waits

function Work() {
  const t = useTranslations("admin.dashboard");
  const a = useTranslations("admin.assistant");
  const api = useAdminApi();
  const { user } = useSession();
  const refunder = canRefund(user);
  const { pending, failed, low } = useWatch();
  const refunds = useQuery({
    queryKey: refundsKey("REFUND_REQUIRED", 1),
    queryFn: () => api.listRefunds("REFUND_REQUIRED", 1),
    enabled: refunder,
    retry,
    refetchInterval: REFRESH_MS,
  });
  return (
    <section aria-labelledby="dashboard-work" className="flex flex-col gap-4">
      <h2 id="dashboard-work" className="text-subtitle font-semibold">
        {t("work")}
      </h2>
      <ul className={cn("grid gap-4", refunder ? "grid-cols-2 xl:grid-cols-4" : "grid-cols-3")}>
        <Tile icon={ClipboardList} label={t("pending")} unit="orders" query={pending} href={adminOrdersHref(PENDING)} />
        <Tile icon={PackageX} label={t("failed")} unit="orders" query={failed} href={adminOrdersHref(FAILED)} />
        {refunder ? (
          <Tile icon={Undo2} label={t("refunds")} unit="orders" query={refunds} href={refundsHref("REFUND_REQUIRED")} />
        ) : null}
        <Tile icon={Shirt} label={t("lowStock")} unit="variants" query={low} href={inventoryHref({ lowStock: true })} />
      </ul>
      {refunder ? null : (
        <div className="grid grid-cols-3 items-start gap-4">
          <OrdersBox title={a("pending")} query={pending} all={adminOrdersHref(PENDING)} />
          <OrdersBox title={a("failed")} query={failed} all={adminOrdersHref(FAILED)} />
          <StockBox query={low} />
        </div>
      )}
    </section>
  );
}

function Tile({
  icon: Icon,
  label,
  unit,
  query,
  href,
}: {
  icon: LucideIcon;
  label: string;
  unit: "orders" | "variants";
  query: { data?: { total: number }; isError: boolean };
  href: string;
}) {
  const t = useTranslations("admin.dashboard");
  const total = query.data?.total;
  return (
    <li>
      <Link
        href={href}
        className="flex h-full items-start justify-between gap-3 border border-border p-4 hover:border-foreground"
      >
        <span className="flex flex-col gap-1">
          <span className="text-small font-medium">{label}</span>
          <span className={cn("text-title font-semibold", total ? "text-wine" : "text-muted")}>{total ?? "—"}</span>
          <span className={cn("text-caption", total === undefined && query.isError ? "text-danger" : "text-muted")}>
            {total === undefined ? t(query.isError ? "failedLoad" : "loading") : total === 0 ? t("nothing") : t(unit)}
          </span>
        </span>
        <Icon aria-hidden className="size-6 shrink-0 text-muted" strokeWidth={1.5} />
      </Link>
    </li>
  );
}

// ------------------------------------------------------------------------------ how it sells

function useSales({ from, to }: DayRange, live: boolean) {
  const { coreApi } = useAuth();
  const { user } = useSession();
  return useQuery({
    queryKey: reportKey(from, to),
    queryFn: () => fetchReport(coreApi, from, to),
    enabled: user?.role === "ADMIN",
    retry,
    refetchInterval: live ? REFRESH_MS : false,
    // Another period keeps the frame until its numbers arrive.
    placeholderData: keepPreviousData,
  });
}

function Sales({ period }: { period: DashboardPeriod }) {
  const t = useTranslations("admin.dashboard");
  const today = vietnamToday();
  const range = periodRange(period, today);
  const current = useSales(range, true);
  const before = useSales(previousRange(period, today), false);
  // One day is no line: today's chart shows the week it ends.
  const week = useSales(period === "today" ? periodRange("7d", today) : range, true);
  return (
    <section aria-labelledby="dashboard-sales" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-4">
        <h2 id="dashboard-sales" className="text-subtitle font-semibold">
          {t("sales")}
        </h2>
        <Link href={reportsHref(range)} className="text-small underline underline-offset-4">
          {t("fullReport")}
        </Link>
      </div>
      <FilterTabs
        label={t("period")}
        tabs={DASHBOARD_PERIODS.map((value) => ({ value, label: t(`periods.${value}`), href: dashboardHref(value) }))}
        current={period}
      />
      {current.data ? (
        <div
          aria-busy={current.isPlaceholderData || undefined}
          className={cn("flex flex-col gap-4 transition-opacity", current.isPlaceholderData && "opacity-60")}
        >
          <Numbers
            data={current.data}
            before={before.isPlaceholderData ? undefined : before.data}
            period={period}
          />
          <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <Revenue data={week.data} error={week.error} onRetry={() => void week.refetch()} weekly={period === "today"} />
            <Statuses data={current.data} />
          </div>
          <BestSellers data={current.data} />
        </div>
      ) : (
        <ListState
          pending={current.isPending}
          error={current.error}
          empty={null}
          onRetry={() => void current.refetch()}
        />
      )}
    </section>
  );
}

function Numbers({
  data,
  before,
  period,
}: {
  data: ReportSummary;
  before: ReportSummary | undefined;
  period: DashboardPeriod;
}) {
  const t = useTranslations("admin.dashboard");
  const format = useFormatter();
  const note = (now: number | null, then: number | null | undefined) =>
    now === null ? (
      t("noneDelivered")
    ) : (
      <Change ratio={change(now, then ?? null)} known={before !== undefined} period={period} />
    );
  return (
    <dl className="grid grid-cols-2 gap-4 xl:grid-cols-4">
      <StatCard label={t("revenue")} value={formatVnd(data.revenue)} note={note(data.revenue, before?.revenue)} />
      <StatCard
        label={t("orderCount")}
        value={format.number(data.order_count)}
        note={note(data.order_count, before?.order_count)}
      />
      <StatCard
        label={t("delivered")}
        value={format.number(data.delivered_count)}
        note={note(data.delivered_count, before?.delivered_count)}
      />
      <StatCard label={t("aov")} value={data.aov === null ? "—" : formatVnd(data.aov)} note={note(data.aov, before?.aov)} />
    </dl>
  );
}

/** "▲ 12% so với 30 ngày trước"; the arrow says the direction, not only the color. */
function Change({ ratio, known, period }: { ratio: number | null; known: boolean; period: DashboardPeriod }) {
  const t = useTranslations("admin.dashboard");
  const format = useFormatter();
  if (!known) return <>&nbsp;</>; // the line keeps its height while the other period loads
  if (ratio === null) return <>{t("noComparison")}</>;
  const percent = format.number(Math.abs(ratio), { style: "percent", maximumFractionDigits: 1 });
  const direction = ratio > 0 ? "up" : ratio < 0 ? "down" : "same";
  return (
    <>
      <span className={cn("font-medium", ratio > 0 && "text-success", ratio < 0 && "text-danger")}>
        {t(`change.${direction}`, { percent })}
      </span>{" "}
      {t(`versus.${period}`)}
    </>
  );
}

function Card({ id, title, note, children }: { id: string; title: string; note?: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="flex min-w-0 flex-col gap-4 border border-border p-6">
      <div className="flex flex-col gap-1">
        <h3 id={id} className="text-small font-semibold">
          {title}
        </h3>
        {note ? <p className="text-caption text-muted">{note}</p> : null}
      </div>
      {children}
    </section>
  );
}

/** The numbers of the chart above it as a table, closed until asked for. */
function AsTable({ children }: { children: ReactNode }) {
  const t = useTranslations("admin.dashboard");
  return (
    <details className="text-small">
      <summary className="w-fit cursor-pointer text-caption text-muted underline underline-offset-4">
        {t("asTable")}
      </summary>
      <div className="mt-3 max-h-80 overflow-y-auto">{children}</div>
    </details>
  );
}

const Space = ({ height }: { height: number }) => <div style={{ height }} />;

function useDay() {
  const t = useTranslations("admin.reports");
  return (date: string) => t("day", { day: date.slice(8, 10), month: date.slice(5, 7) });
}

function Revenue({
  data,
  error,
  onRetry,
  weekly,
}: {
  data: ReportSummary | undefined;
  error: unknown;
  onRetry: () => void;
  weekly: boolean;
}) {
  const t = useTranslations("admin.dashboard");
  const format = useFormatter();
  const day = useDay();
  const orders = (count: number) => t("orderLine", { count });
  return (
    <Card id="dashboard-revenue" title={t(weekly ? "revenueWeek" : "revenueByDay")} note={t("revenueNote")}>
      {data ? (
        <>
          <Suspense fallback={<Space height={260} />}>
            <RevenueChart
              days={data.revenue_by_day}
              dayLabel={day}
              axisLabel={(value) => format.number(value, { notation: "compact", maximumFractionDigits: 1 })}
              describe={(row: DayRow) => [formatVnd(row.revenue), day(row.date), orders(row.orders)]}
            />
          </Suspense>
          <AsTable>
            <DataTable label={t("revenueByDay")}>
              <thead>
                <tr>
                  <Th>{t("columns.day")}</Th>
                  <Th className="text-right">{t("columns.revenue")}</Th>
                  <Th className="text-right">{t("columns.orders")}</Th>
                </tr>
              </thead>
              <tbody className="tabular-nums">
                {data.revenue_by_day.map((row) => (
                  <tr key={row.date}>
                    <Td>{day(row.date)}</Td>
                    <Td className="text-right">{formatVnd(row.revenue)}</Td>
                    <Td className="text-right">{row.orders}</Td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          </AsTable>
        </>
      ) : (
        <ListState pending={!error} error={error} empty={null} onRetry={onRetry} />
      )}
    </Card>
  );
}

function Statuses({ data }: { data: ReportSummary }) {
  const t = useTranslations("admin.dashboard");
  const format = useFormatter();
  const parts = groupOrders(data.orders_by_status);
  const total = parts.reduce((sum, part) => sum + part.count, 0);
  const share = (count: number) =>
    format.number(total ? count / total : 0, { style: "percent", maximumFractionDigits: 1 });
  return (
    <Card id="dashboard-statuses" title={t("statuses")}>
      {total ? (
        <>
          <div className="relative">
            <Suspense fallback={<Space height={200} />}>
              <StatusDonut
                parts={parts}
                describe={(row: PartRow) => [
                  t("orderLine", { count: row.count }),
                  t(`groups.${row.group}`),
                  share(row.count),
                ]}
              />
            </Suspense>
            <p className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-section font-semibold">{format.number(total)}</span>
              <span className="text-caption text-muted">{t("orders")}</span>
            </p>
          </div>
          <ul aria-label={t("statuses")} className="flex flex-col gap-2 text-small">
            {parts.map(({ group, count }) => (
              <li key={group} className="flex items-center gap-2">
                <span aria-hidden className={cn("size-3 shrink-0", SWATCH[group])} />
                <span className="flex-1">{t(`groups.${group}`)}</span>
                <span className="font-medium tabular-nums">{format.number(count)}</span>
                <span className="w-14 text-right text-muted tabular-nums">{share(count)}</span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="text-small text-muted">{t("noOrders")}</p>
      )}
    </Card>
  );
}

function BestSellers({ data }: { data: ReportSummary }) {
  const t = useTranslations("admin.dashboard");
  const products = data.top_products.slice(0, TOP);
  return (
    <Card id="dashboard-top" title={t("top", { count: TOP })} note={products.length ? t("topNote") : undefined}>
      {products.length ? (
        <>
          <Suspense fallback={<Space height={products.length * 44} />}>
            <TopProductsChart
              products={products}
              describe={(row: ProductRow) => [
                t("sold", { count: row.quantity }),
                row.product_name,
                formatVnd(row.revenue),
              ]}
            />
          </Suspense>
          <AsTable>
            <DataTable label={t("top", { count: TOP })}>
              <thead>
                <tr>
                  <Th>{t("columns.product")}</Th>
                  <Th className="text-right">{t("columns.sold")}</Th>
                  <Th className="text-right">{t("columns.revenue")}</Th>
                </tr>
              </thead>
              <tbody className="tabular-nums">
                {products.map((product) => (
                  <tr key={product.product_id}>
                    <Td>
                      <Link href={productHref(product.product_id)} className="underline underline-offset-4">
                        {product.product_name}
                      </Link>
                    </Td>
                    <Td className="text-right">{product.quantity}</Td>
                    <Td className="text-right">{formatVnd(product.revenue)}</Td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          </AsTable>
        </>
      ) : (
        <p className="text-small text-muted">{t("noSales")}</p>
      )}
    </Card>
  );
}
