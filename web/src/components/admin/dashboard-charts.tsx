"use client";

// The charts of the dashboard (ADR 0052), in a file of their own so that Recharts is downloaded
// with that screen only. Each one is hidden from screen readers: the dashboard puts the same
// numbers beside it, in a legend or a table.
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { OrderGroup } from "@/lib/admin/order-groups";

export const CHART_HEIGHT = 260;

const TICK = { fill: "var(--color-muted)", fontSize: 13 } as const;
const FILL: Record<OrderGroup, string> = {
  processing: "var(--color-chart-processing)",
  shipping: "var(--color-chart-shipping)",
  delivered: "var(--color-chart-delivered)",
  failed: "var(--color-chart-failed)",
  cancelled: "var(--color-chart-cancelled)",
};

type Hovered<Row> = { active?: boolean; payload?: readonly { payload?: Row }[] };

/** The number first, then what it is of. */
function Tip({ lines: [value, ...rest] }: { lines: string[] }) {
  return (
    <div className="border border-border bg-background px-3 py-2 text-caption shadow-float">
      <p className="font-semibold">{value}</p>
      {rest.map((line) => (
        <p key={line} className="text-muted">
          {line}
        </p>
      ))}
    </div>
  );
}

/** A `Tooltip` content that reads the hovered row. */
function tip<Row>(lines: (row: Row) => string[]) {
  return function Content({ active, payload }: Hovered<Row>) {
    const row = payload?.[0]?.payload;
    return active && row ? <Tip lines={lines(row)} /> : null;
  };
}

export type DayRow = { date: string; revenue: number; orders: number };

export function RevenueChart({
  days,
  dayLabel,
  axisLabel,
  describe,
}: {
  days: DayRow[];
  dayLabel: (date: string) => string;
  axisLabel: (value: number) => string;
  describe: (row: DayRow) => string[];
}) {
  return (
    <div aria-hidden>
      <ResponsiveContainer width="100%" height={CHART_HEIGHT}>
        <AreaChart data={days} margin={{ top: 8, right: 16, bottom: 0, left: 0 }} accessibilityLayer={false}>
          <CartesianGrid vertical={false} stroke="var(--color-border)" />
          <XAxis
            dataKey="date"
            tickFormatter={dayLabel}
            tick={TICK}
            tickLine={false}
            axisLine={{ stroke: "var(--color-border)" }}
            minTickGap={28}
          />
          <YAxis tickFormatter={axisLabel} tick={TICK} tickLine={false} axisLine={false} width={64} />
          <Tooltip content={tip(describe)} cursor={{ stroke: "var(--color-muted)", strokeWidth: 1 }} />
          <Area
            dataKey="revenue"
            type="monotone"
            stroke="var(--color-wine)"
            strokeWidth={2}
            fill="var(--color-wine)"
            fillOpacity={0.1}
            activeDot={{ r: 5, stroke: "var(--color-background)", strokeWidth: 2 }}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export type PartRow = { group: OrderGroup; count: number };

export function StatusDonut({ parts, describe }: { parts: PartRow[]; describe: (row: PartRow) => string[] }) {
  const shown = parts.filter((part) => part.count > 0);
  return (
    <div aria-hidden>
      <ResponsiveContainer width="100%" height={200}>
        <PieChart accessibilityLayer={false}>
          <Pie
            data={shown.map((part) => ({ ...part, fill: FILL[part.group] }))}
            dataKey="count"
            nameKey="group"
            innerRadius={66}
            outerRadius={94}
            startAngle={90}
            endAngle={-270}
            stroke="var(--color-background)"
            strokeWidth={shown.length > 1 ? 2 : 0}
          />
          <Tooltip content={tip(describe)} />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}

export type ProductRow = { product_name: string; quantity: number; revenue: number };

const ROW_HEIGHT = 44;
const NAME_LENGTH = 26;
const short = (name: string) => (name.length > NAME_LENGTH ? `${name.slice(0, NAME_LENGTH - 1).trimEnd()}…` : name);

export function TopProductsChart({
  products,
  describe,
}: {
  products: ProductRow[];
  describe: (row: ProductRow) => string[];
}) {
  return (
    <div aria-hidden>
      <ResponsiveContainer width="100%" height={products.length * ROW_HEIGHT}>
        <BarChart
          data={products}
          layout="vertical"
          margin={{ top: 0, right: 48, bottom: 0, left: 0 }}
          accessibilityLayer={false}
        >
          <XAxis type="number" hide domain={[0, "dataMax"]} />
          <YAxis
            type="category"
            dataKey="product_name"
            tickFormatter={short}
            tick={{ fill: "var(--color-foreground)", fontSize: 14 }}
            tickLine={false}
            axisLine={false}
            width={200}
          />
          <Tooltip content={tip(describe)} cursor={{ fill: "var(--color-surface)" }} />
          <Bar dataKey="quantity" fill="var(--color-wine)" barSize={18} radius={[0, 4, 4, 0]}>
            <LabelList dataKey="quantity" position="right" fill="var(--color-foreground)" fontSize={14} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
