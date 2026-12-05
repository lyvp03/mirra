"use client";

// Screen A10 (UC26; plan C9 section 5, D16-D18, D24): Admin only. The period is in the address
// (a preset or two Vietnam days); revenue counts delivered orders with their shipping. The bars
// are plain HTML (no chart library, D24), each with its numbers in words for screen readers and
// in a tooltip. The AI part comes from ai-service and is null when it did not answer (UC26 2a).
import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { useId, useState, type FormEvent, type ReactNode } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import {
  daysIn,
  MAX_REPORT_DAYS,
  PERIOD_PRESETS,
  reportsHref,
  type ReportPeriod,
} from "@/lib/admin/report-period";
import type { AiUsage, ReportSummary } from "@/lib/admin/report-schemas";
import { downloadReport, useReport } from "@/lib/admin/reports";
import { errorMessage } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";
import { productHref } from "@/lib/chat/links";
import { ORDER_STATUSES } from "@/lib/orders/schemas";
import { cn } from "@/lib/utils";

import { DataTable, FilterTabs, ListState, PageHeader, Td, Th } from "./table";

/** The budget meter turns to a warning from here (B5 7-2, `ai.budget_usd_month`). */
const BUDGET_WARNING = 0.8;

/** A Vietnam day (`YYYY-MM-DD`) as "05/12", the day being already the shop's. */
function useDay() {
  const t = useTranslations("admin.reports");
  return (day: string) => t("day", { day: day.slice(8, 10), month: day.slice(5, 7) });
}

function useUsd() {
  const format = useFormatter();
  return (amount: number) =>
    format.number(amount, { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function usePercent() {
  const format = useFormatter();
  return (ratio: number) => format.number(ratio, { style: "percent", maximumFractionDigits: 1 });
}

/** A known value by its text; anything newer as it is. */
function useLabel(group: "features" | "jobKinds" | "roles") {
  const t = useTranslations("admin.reports");
  return (value: string) => (t.has(`${group}.${value}`) ? t(`${group}.${value}`) : value);
}

export function ReportsScreen({ period }: { period: ReportPeriod }) {
  const t = useTranslations("admin.reports");
  const a = useTranslations("admin");
  const { user } = useSession();
  const report = useReport(period.from, period.to);
  const day = useDay();

  if (user?.role !== "ADMIN") return <Banner tone="info">{a("adminOnly")}</Banner>;

  const tabs = [
    ...PERIOD_PRESETS.map((preset) => ({ value: preset as string, label: t(`presets.${preset}`), href: reportsHref({ preset }) })),
    ...(period.preset ? [] : [{ value: "custom", label: t("presets.custom"), href: reportsHref(period) }]),
  ];
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={t("title")}
        subtitle={t("subtitle", { from: day(period.from), to: day(period.to), days: daysIn(period.from, period.to) })}
      >
        <CsvButton from={period.from} to={period.to} />
      </PageHeader>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <FilterTabs label={t("period")} tabs={tabs} current={period.preset ?? "custom"} />
        <CustomPeriod key={`${period.from}${period.to}`} period={period} />
      </div>
      {period.invalid ? <Banner tone="info">{t("invalidPeriod", { max: MAX_REPORT_DAYS })}</Banner> : null}
      {report.data ? (
        <Report data={report.data} />
      ) : (
        <ListState pending={report.isPending} error={report.error} empty={null} onRetry={() => void report.refetch()} />
      )}
    </div>
  );
}

function CustomPeriod({ period }: { period: ReportPeriod }) {
  const t = useTranslations("admin.reports");
  const router = useRouter();
  const id = useId();
  const [from, setFrom] = useState(period.from);
  const [to, setTo] = useState(period.to);
  const [wrong, setWrong] = useState(false);
  function submit(event: FormEvent) {
    event.preventDefault();
    const days = from && to ? daysIn(from, to) : 0;
    if (days < 1 || days > MAX_REPORT_DAYS) {
      setWrong(true);
      return;
    }
    setWrong(false);
    router.push(reportsHref({ from, to }));
  }
  const field = "h-9 border border-border bg-background px-2 text-small aria-invalid:border-danger";
  return (
    <form onSubmit={submit} aria-label={t("customPeriod")} noValidate className="flex flex-wrap items-end gap-2">
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-from`} className="text-caption font-medium">
          {t("from")}
        </label>
        <input
          id={`${id}-from`}
          type="date"
          value={from}
          onChange={(event) => setFrom(event.target.value)}
          aria-invalid={wrong || undefined}
          aria-describedby={wrong ? `${id}-error` : undefined}
          className={field}
        />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-to`} className="text-caption font-medium">
          {t("to")}
        </label>
        <input
          id={`${id}-to`}
          type="date"
          value={to}
          onChange={(event) => setTo(event.target.value)}
          aria-invalid={wrong || undefined}
          aria-describedby={wrong ? `${id}-error` : undefined}
          className={field}
        />
      </div>
      <Button type="submit" size="sm" variant="outline">
        {t("apply")}
      </Button>
      {wrong ? (
        <p id={`${id}-error`} className="w-full text-caption text-danger">
          {t("invalidPeriod", { max: MAX_REPORT_DAYS })}
        </p>
      ) : null}
    </form>
  );
}

/** "Xuất CSV": read with the Bearer, saved through a Blob (D18). */
function CsvButton({ from, to }: { from: string; to: string }) {
  const t = useTranslations("admin.reports");
  const errors = useTranslations("errors");
  const { coreApi } = useAuth();
  const download = useMutation({ mutationFn: () => downloadReport(coreApi, from, to) });
  return (
    <div className="flex flex-col items-end gap-1">
      <Button variant="outline" disabled={download.isPending} aria-busy={download.isPending} onClick={() => download.mutate()}>
        {download.isPending ? t("exporting") : t("export")}
      </Button>
      {download.error ? (
        <p role="alert" className="text-caption text-danger">
          {t("exportFailed")} {errorMessage(errors, download.error)}
        </p>
      ) : null}
    </div>
  );
}

/** The B8 `StatCard`: a label, a number, and a line under it. */
function StatCard({ label, value, note, tone }: { label: string; value: string; note?: ReactNode; tone?: "warning" }) {
  return (
    <div className="flex flex-col gap-1 border border-border p-4">
      <dt className="text-caption text-muted">{label}</dt>
      <dd className="text-section font-medium">{value}</dd>
      {note ? <dd className={cn("text-caption", tone === "warning" ? "text-warning" : "text-muted")}>{note}</dd> : null}
    </div>
  );
}

function Report({ data }: { data: ReportSummary }) {
  const t = useTranslations("admin.reports");
  const usd = useUsd();
  const budget = data.ai?.budget;
  const budgetWarning = budget ? budget.warning || budget.ratio >= BUDGET_WARNING : false;
  return (
    <>
      <dl className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <StatCard label={t("stats.revenue")} value={formatVnd(data.revenue)} note={t("stats.revenueNote")} />
        <StatCard label={t("stats.orders")} value={String(data.order_count)} />
        <StatCard label={t("stats.delivered")} value={String(data.delivered_count)} />
        <StatCard label={t("stats.aov")} value={data.aov === null ? "—" : formatVnd(data.aov)} />
        <StatCard
          label={t("stats.aiCost")}
          value={budget ? t("stats.aiCostValue", { spent: usd(budget.spent_usd), cap: usd(budget.cap_usd) }) : "—"}
          note={budget ? (budgetWarning ? t("budgetWarning") : undefined) : t("noData")}
          tone={budgetWarning ? "warning" : undefined}
        />
      </dl>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <RevenueByDay data={data} />
        <OrdersByStatus data={data} />
      </div>
      <TopProducts data={data} />
      <AiSection ai={data.ai} conversion={data.tryon_conversion} />
    </>
  );
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 border border-border p-6">
      <h2 id={id} className="text-subtitle">
        {title}
      </h2>
      {children}
    </section>
  );
}

/** Vertical bars, one per day, with the first, middle and last days under them. */
function DayBars({
  label,
  days,
  describe,
}: {
  label: string;
  days: { date: string; value: number }[];
  describe: (day: { date: string; value: number }) => string;
}) {
  const day = useDay();
  const max = Math.max(0, ...days.map((row) => row.value));
  const ticks = days.length ? [...new Set([0, Math.floor((days.length - 1) / 2), days.length - 1])] : [];
  return (
    <figure className="flex flex-col gap-2">
      <ol aria-label={label} className="flex h-40 items-end gap-0.5 border-b border-border">
        {days.map((row) => {
          const text = describe(row);
          return (
            <li key={row.date} title={text} className="group relative flex h-full min-w-0 flex-1 items-end">
              <span className="sr-only">{text}</span>
              <span
                aria-hidden
                className="block w-full bg-foreground group-hover:bg-wine"
                style={{ height: max ? `${(row.value / max) * 100}%` : "0%", minHeight: row.value ? 2 : 0 }}
              />
            </li>
          );
        })}
      </ol>
      <div aria-hidden className="relative h-4 text-caption text-muted">
        {ticks.map((index) => (
          <span
            key={index}
            className="absolute -translate-x-1/2 whitespace-nowrap first:translate-x-0 last:-translate-x-full"
            style={{ left: `${days.length > 1 ? (index / (days.length - 1)) * 100 : 0}%` }}
          >
            {day(days[index].date)}
          </span>
        ))}
      </div>
    </figure>
  );
}

function RevenueByDay({ data }: { data: ReportSummary }) {
  const t = useTranslations("admin.reports");
  const day = useDay();
  const orders = new Map(data.revenue_by_day.map((row) => [row.date, row.orders]));
  return (
    <Section id="report-revenue" title={t("revenueByDay")}>
      <DayBars
        label={t("revenueByDay")}
        days={data.revenue_by_day.map((row) => ({ date: row.date, value: row.revenue }))}
        describe={(row) =>
          t("dayLine", { date: day(row.date), revenue: formatVnd(row.value), orders: orders.get(row.date) ?? 0 })
        }
      />
    </Section>
  );
}

/** A horizontal bar with its label and value on one line. */
function Bar({ label, value, ratio }: { label: string; value: string; ratio: number }) {
  return (
    <li className="flex flex-col gap-1 text-small">
      <span className="flex justify-between gap-3">
        <span>{label}</span>
        <span className="font-medium">{value}</span>
      </span>
      <span aria-hidden className="block h-2 bg-surface">
        <span className="block h-full bg-foreground" style={{ width: `${Math.min(1, Math.max(0, ratio)) * 100}%` }} />
      </span>
    </li>
  );
}

function OrdersByStatus({ data }: { data: ReportSummary }) {
  const t = useTranslations("admin.reports");
  const statuses = useTranslations("orders.status");
  // Known statuses in the order of their life, then anything newer.
  const keys = [
    ...ORDER_STATUSES.filter((status) => status in data.orders_by_status),
    ...Object.keys(data.orders_by_status).filter((key) => !(ORDER_STATUSES as readonly string[]).includes(key)),
  ];
  const max = Math.max(0, ...Object.values(data.orders_by_status));
  return (
    <Section id="report-statuses" title={t("ordersByStatus")}>
      {keys.length ? (
        <ul aria-label={t("ordersByStatus")} className="flex flex-col gap-3">
          {keys.map((key) => (
            <Bar
              key={key}
              label={statuses.has(key as never) ? statuses(key as never) : key}
              value={String(data.orders_by_status[key])}
              ratio={max ? data.orders_by_status[key] / max : 0}
            />
          ))}
        </ul>
      ) : (
        <p className="text-small text-muted">{t("noOrders")}</p>
      )}
    </Section>
  );
}

function TopProducts({ data }: { data: ReportSummary }) {
  const t = useTranslations("admin.reports");
  return (
    <Section id="report-top" title={t("topProducts")}>
      {data.top_products.length ? (
        <DataTable label={t("topProducts")}>
          <thead>
            <tr>
              <Th className="w-12">{t("columns.rank")}</Th>
              <Th>{t("columns.product")}</Th>
              <Th className="text-right">{t("columns.quantity")}</Th>
              <Th className="text-right">{t("columns.revenue")}</Th>
            </tr>
          </thead>
          <tbody>
            {data.top_products.map((product, index) => (
              <tr key={product.product_id}>
                <Td>{index + 1}</Td>
                <Td>
                  {productHref(product.slug) ? (
                    <Link href={productHref(product.slug)!} className="underline underline-offset-4">
                      {product.product_name}
                    </Link>
                  ) : (
                    product.product_name
                  )}
                </Td>
                <Td className="text-right">{product.quantity}</Td>
                <Td className="text-right whitespace-nowrap">{formatVnd(product.revenue)}</Td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      ) : (
        <p className="text-small text-muted">{t("noSales")}</p>
      )}
    </Section>
  );
}

function AiSection({ ai, conversion }: { ai: AiUsage | null; conversion: ReportSummary["tryon_conversion"] }) {
  const t = useTranslations("admin.reports");
  const percent = usePercent();
  return (
    <Section id="report-ai" title={t("ai")}>
      {ai ? <AiUsageView ai={ai} /> : <p className="text-small text-muted">{t("noData")}</p>}
      <div className="flex flex-col gap-2 border-t border-border pt-4">
        <h3 className="text-small font-medium">{t("conversion")}</h3>
        {conversion ? (
          <dl className="grid grid-cols-3 gap-4">
            <StatCard label={t("tried")} value={String(conversion.tried)} />
            <StatCard label={t("bought")} value={String(conversion.bought)} />
            <StatCard label={t("rate")} value={conversion.rate === null ? "—" : percent(conversion.rate)} />
          </dl>
        ) : (
          <p className="text-small text-muted">{t("noData")}</p>
        )}
      </div>
    </Section>
  );
}

function AiUsageView({ ai }: { ai: AiUsage }) {
  const t = useTranslations("admin.reports");
  const usd = useUsd();
  const percent = usePercent();
  const day = useDay();
  const feature = useLabel("features");
  const kind = useLabel("jobKinds");
  const role = useLabel("roles");
  const format = useFormatter();
  const { budget } = ai;
  const warning = budget.warning || budget.ratio >= BUDGET_WARNING;
  const maxCost = Math.max(0, ...ai.costs.map((cost) => cost.cost_usd));
  const conversations = ai.conversations.reduce((sum, row) => sum + row.count, 0);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-baseline justify-between gap-3 text-small">
          <span id="budget-label" className="font-medium">
            {t("budget")}
          </span>
          <span>{t("budgetLine", { spent: usd(budget.spent_usd), cap: usd(budget.cap_usd), ratio: percent(budget.ratio) })}</span>
        </div>
        <div
          role="meter"
          aria-labelledby="budget-label"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(Math.min(1, budget.ratio) * 100)}
          aria-valuetext={percent(budget.ratio)}
          className="h-3 bg-surface"
        >
          <span
            className={cn("block h-full", warning ? "bg-warning" : "bg-foreground")}
            style={{ width: `${Math.min(1, budget.ratio) * 100}%` }}
          />
        </div>
        {warning ? <p className="text-caption text-warning">{t("budgetWarning")}</p> : null}
      </div>

      <dl className="grid grid-cols-2 gap-4 lg:grid-cols-3">
        <StatCard
          label={t("tryonJobs")}
          value={String(ai.tryon_jobs.reduce((sum, job) => sum + job.total, 0))}
        />
        <StatCard
          label={t("webcam")}
          value={t("seconds", { seconds: format.number(ai.webcam_seconds) })}
        />
        <StatCard label={t("conversations")} value={String(conversations)} />
      </dl>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="flex flex-col gap-2">
          <h3 className="text-small font-medium">{t("costByFeature")}</h3>
          {ai.costs.length ? (
            <ul aria-label={t("costByFeature")} className="flex flex-col gap-3">
              {ai.costs.map((cost) => (
                <Bar
                  key={cost.feature}
                  label={feature(cost.feature)}
                  value={usd(cost.cost_usd)}
                  ratio={maxCost ? cost.cost_usd / maxCost : 0}
                />
              ))}
            </ul>
          ) : (
            <p className="text-small text-muted">{t("noCosts")}</p>
          )}
        </div>
        <div className="flex flex-col gap-2">
          <h3 className="text-small font-medium">{t("costByDay")}</h3>
          {ai.by_day.length ? (
            <DayBars
              label={t("costByDay")}
              days={ai.by_day.map((row) => ({ date: row.date, value: row.cost_usd }))}
              describe={(row) => t("costDayLine", { date: day(row.date), cost: usd(row.value) })}
            />
          ) : (
            <p className="text-small text-muted">{t("noCosts")}</p>
          )}
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="flex flex-col gap-2">
          <h3 className="text-small font-medium">{t("tryonByKind")}</h3>
          {ai.tryon_jobs.length ? (
            <DataTable label={t("tryonByKind")}>
              <thead>
                <tr>
                  <Th>{t("columns.kind")}</Th>
                  <Th className="text-right">{t("columns.total")}</Th>
                  <Th className="text-right">{t("columns.completed")}</Th>
                  <Th className="text-right">{t("columns.failed")}</Th>
                  <Th className="text-right">{t("columns.successRate")}</Th>
                </tr>
              </thead>
              <tbody>
                {ai.tryon_jobs.map((job) => (
                  <tr key={job.kind}>
                    <Td>{kind(job.kind)}</Td>
                    <Td className="text-right">{job.total}</Td>
                    <Td className="text-right">{job.completed}</Td>
                    <Td className="text-right">{job.failed}</Td>
                    <Td className="text-right">{job.success_rate === null ? "—" : percent(job.success_rate)}</Td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          ) : (
            <p className="text-small text-muted">{t("noJobs")}</p>
          )}
        </div>
        <div className="flex flex-col gap-2">
          <h3 className="text-small font-medium">{t("conversationsByRole")}</h3>
          {ai.conversations.length ? (
            <ul className="flex flex-col gap-1 text-small">
              {ai.conversations.map((row) => (
                <li key={row.role} className="flex justify-between gap-3 border-b border-border py-1">
                  <span>{role(row.role)}</span>
                  <span className="font-medium">{row.count}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-small text-muted">{t("noConversations")}</p>
          )}
        </div>
      </div>
    </div>
  );
}
