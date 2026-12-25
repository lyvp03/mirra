// The first screen of the back office (ADR 0052): the work tiles, the sales of a period against the
// one before, the numbers behind each chart, and what Staff do not see. jsdom has no size, so
// Recharts draws nothing here: e2e/admin.spec.ts looks at the drawings.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { change, dashboardHref, dashboardPeriod, periodRange, previousRange } from "@/lib/admin/dashboard-period";
import { groupOrders } from "@/lib/admin/order-groups";
import { addDays, vietnamToday } from "@/lib/admin/report-period";
import { ADMIN, adminOrderSummary, pageOf, refundRow, STAFF, stockRow } from "@/test/admin";
import { reportSummary } from "@/test/administration";
import { fakeCore, json, problem, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { DashboardScreen } from "./dashboard";
// The screen loads its charts when it needs them; read here, Recharts is not timed by a test.
import "./dashboard-charts";

vi.mock("next/navigation", () => ({
  usePathname: () => "/admin",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const t = vi_.admin.dashboard;
const PENDING = "GET /admin/orders?status=AWAITING_CONFIRMATION&page=1&page_size=20";
const FAILED = "GET /admin/orders?status=DELIVERY_FAILED&page=1&page_size=20";
const LOW = "GET /admin/inventory?low_stock=true&page=1&page_size=20";
const REFUNDS = "GET /admin/refunds?status=REFUND_REQUIRED&page=1&page_size=20";
const today = vietnamToday();
const report = (from: number, to = 0) =>
  `GET /admin/reports/summary?from=${addDays(today, from)}&to=${addDays(today, to)}`;

function shop(user = ADMIN) {
  return fakeCore({
    ...signedInRoutes(user),
    [PENDING]: () => json(200, pageOf([adminOrderSummary({ code: "2612250042" })], 1, 20, 12)),
    [FAILED]: () => json(200, pageOf([])),
    [LOW]: () => json(200, pageOf([stockRow({ product_name: "Linh Lan Dress", stock: 2 })], 1, 20, 7)),
    [REFUNDS]: () => json(200, pageOf([refundRow()], 1, 20, 3)),
    [report(-29)]: () => json(200, reportSummary()),
    [report(-59, -30)]: () =>
      json(200, reportSummary({ revenue: 2_050_000, order_count: 2, delivered_count: 2, aov: null })),
  });
}

const tile = (label: string) => screen.getByRole("link", { name: new RegExp(`^${label}`) });
const card = (label: string) => screen.getByText(label, { selector: "dt" }).parentElement!;

describe("the periods of the dashboard", () => {
  it("reads the address, 30 days by default", () => {
    expect(["today", "7d", "30d", "year", undefined, ["7d", "today"]].map(dashboardPeriod)).toEqual([
      "today",
      "7d",
      "30d",
      "30d",
      "30d",
      "30d",
    ]);
    expect(dashboardHref("30d")).toBe("/admin");
    expect(dashboardHref("today")).toBe("/admin?period=today");
  });

  it("compares with as many days just before", () => {
    expect(periodRange("7d", "2026-12-25")).toEqual({ from: "2026-12-19", to: "2026-12-25" });
    expect(previousRange("7d", "2026-12-25")).toEqual({ from: "2026-12-12", to: "2026-12-18" });
    expect(periodRange("today", "2026-12-25")).toEqual({ from: "2026-12-25", to: "2026-12-25" });
    expect(previousRange("today", "2026-12-25")).toEqual({ from: "2026-12-24", to: "2026-12-24" });
    expect(change(150, 100)).toBe(0.5);
    expect(change(0, 100)).toBe(-1);
    expect(change(5, 0)).toBeNull();
    expect(change(null, 5)).toBeNull();
  });
});

describe("the parts of the status chart", () => {
  it("add up to every order", () => {
    const parts = groupOrders({
      AWAITING_PAYMENT: 1,
      AWAITING_CONFIRMATION: 2,
      CONFIRMED: 3,
      SHIPPING: 4,
      DELIVERED: 5,
      DELIVERY_FAILED: 6,
      RETURNED: 7,
      CANCELLED: 8,
      SOMETHING_NEW: 9,
    });
    expect(parts).toEqual([
      { group: "processing", count: 15 },
      { group: "shipping", count: 4 },
      { group: "delivered", count: 5 },
      { group: "failed", count: 13 },
      { group: "cancelled", count: 8 },
    ]);
  });
});

describe("the dashboard (ADR 0052)", () => {
  it("counts what waits for the Admin, each count a link to its list", async () => {
    renderApp(<DashboardScreen period="30d" />, shop());

    await waitFor(() => expect(tile(t.pending)).toHaveTextContent("12"));
    expect(tile(t.pending)).toHaveAttribute("href", "/admin/orders?status=AWAITING_CONFIRMATION");
    await waitFor(() => expect(tile(t.failed)).toHaveTextContent(`0${t.nothing}`));
    expect(tile(t.failed)).toHaveAttribute("href", "/admin/orders?status=DELIVERY_FAILED");
    await waitFor(() => expect(tile(t.refunds)).toHaveTextContent("3"));
    expect(tile(t.refunds)).toHaveAttribute("href", "/admin/refunds");
    await waitFor(() => expect(tile(t.lowStock)).toHaveTextContent("7"));
    expect(tile(t.lowStock)).toHaveAttribute("href", "/admin/inventory?low_stock=true");
  });

  it("shows the sales of 30 days against the 30 days before", async () => {
    renderApp(<DashboardScreen period="30d" />, shop());

    await screen.findByText(t.revenue, { selector: "dt" });
    expect(card(t.revenue)).toHaveTextContent("1.640.000đ");
    await waitFor(() => expect(card(t.revenue)).toHaveTextContent(`▼ 20% ${t.versus["30d"]}`));
    expect(card(t.orderCount)).toHaveTextContent(`▲ 100% ${t.versus["30d"]}`);
    expect(card(t.delivered)).toHaveTextContent(t.change.same);
    expect(card(t.aov)).toHaveTextContent(t.noComparison);
    expect(screen.getByRole("link", { name: t.periods["30d"] })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: t.periods["7d"] })).toHaveAttribute("href", "/admin?period=7d");
    expect(screen.getByRole("link", { name: t.fullReport })).toHaveAttribute(
      "href",
      `/admin/reports?from=${addDays(today, -29)}&to=${today}`,
    );
  });

  it("has the numbers of every chart in words", async () => {
    renderApp(<DashboardScreen period="30d" />, shop());

    const statuses = within(await screen.findByRole("list", { name: t.statuses })).getAllByRole("listitem");
    expect(statuses.map((row) => row.textContent)).toEqual([
      `${t.groups.processing}125%`,
      `${t.groups.shipping}00%`,
      `${t.groups.delivered}250%`,
      `${t.groups.failed}00%`,
      `${t.groups.cancelled}125%`,
    ]);
    for (const summary of screen.getAllByText(t.asTable)) fireEvent.click(summary);
    const days = within(screen.getByRole("table", { name: t.revenueByDay })).getAllByRole("row");
    expect(days[1]).toHaveTextContent("01/12995.000đ2");
    const top = screen.getByRole("table", { name: "Top 5 sản phẩm bán chạy" });
    expect(within(top).getByRole("link", { name: "Linh Lan Dress" })).toHaveAttribute(
      "href",
      expect.stringMatching(/^\/admin\/products\//),
    );
  });

  it("draws the last week under today's numbers: one day is no line", async () => {
    const core = shop();
    core.routes[report(0)] = () =>
      json(200, reportSummary({ revenue: 0, aov: null, top_products: [], orders_by_status: {}, order_count: 0 }));
    core.routes[report(-1, -1)] = () => json(200, reportSummary());
    core.routes[report(-6)] = () => json(200, reportSummary());
    renderApp(<DashboardScreen period="today" />, core);

    expect(await screen.findByRole("heading", { name: t.revenueWeek })).toBeInTheDocument();
    await waitFor(() => expect(card(t.revenue)).toHaveTextContent(`▼ 100% ${t.versus.today}`));
    expect(card(t.aov)).toHaveTextContent(`—${t.noneDelivered}`);
    expect(screen.getByText(t.noOrders)).toBeInTheDocument();
    expect(screen.getByText(t.noSales)).toBeInTheDocument();
  });

  it("says a count or the sales could not be read, and tries again", async () => {
    const core = shop();
    core.routes[FAILED] = () => problem(403, "FORBIDDEN");
    core.routes[report(-29)] = () => problem(403, "FORBIDDEN");
    renderApp(<DashboardScreen period="30d" />, core);

    await waitFor(() => expect(tile(t.failed)).toHaveTextContent(`—${t.failedLoad}`));
    const retry = await screen.findByRole("button", { name: vi_.admin.retry });
    core.routes[report(-29)] = () => json(200, reportSummary());
    fireEvent.click(retry);
    expect(await screen.findByText(t.revenue, { selector: "dt" })).toBeInTheDocument();
  });

  it("gives Staff the work with its newest rows, and never asks for sales or refunds", async () => {
    const core = shop(STAFF);
    renderApp(<DashboardScreen period="30d" />, core);

    expect(await screen.findByText("2612250042")).toBeInTheDocument();
    expect(await screen.findByText("Linh Lan Dress")).toBeInTheDocument();
    await waitFor(() => expect(tile(t.pending)).toHaveTextContent("12"));
    expect(screen.queryByRole("heading", { name: t.sales })).not.toBeInTheDocument();
    expect(screen.queryByText(t.refunds)).not.toBeInTheDocument();
    expect(core.calls.filter((call) => /reports|refunds/.test(call.route))).toEqual([]);
  });
});
