// C9 WADM-03: the reports A10 (UC26; plan C9 section 5, D16-D18, D24): the period in the address,
// the stat cards, the bars with their numbers in words, the top products, the AI part or
// "Tạm thời không có dữ liệu", and the CSV read with the Bearer. Against a fake core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { csvFileName } from "@/lib/admin/reports";
import { addDays, daysIn, presetPeriod, reportPeriod, reportsHref, vietnamToday } from "@/lib/admin/report-period";
import { ADMIN, STAFF } from "@/test/admin";
import { reportSummary } from "@/test/administration";
import { fakeCore, json, problem, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { ReportsScreen } from "./reports";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/reports",
  useRouter: () => navigation,
}));

const t = vi_.admin.reports;
const PERIOD = { from: "2026-12-01", to: "2026-12-03", preset: null, invalid: false };
const SUMMARY = "GET /admin/reports/summary?from=2026-12-01&to=2026-12-03";
const EXPORT = "GET /admin/reports/export?from=2026-12-01&to=2026-12-03&format=csv";

afterEach(() => {
  navigation.push.mockReset();
  vi.restoreAllMocks();
});

describe("the report period (C9 WADM-03)", () => {
  it("counts Vietnam days", () => {
    expect(vietnamToday(new Date("2026-12-04T16:59:00Z"))).toBe("2026-12-04");
    expect(vietnamToday(new Date("2026-12-04T17:00:00Z"))).toBe("2026-12-05");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
    expect(daysIn("2026-12-01", "2026-12-01")).toBe(1);
    expect(daysIn("2026-12-02", "2026-12-01")).toBe(0);
  });

  it("turns each preset into its days", () => {
    const today = "2026-12-05";
    expect(presetPeriod("7d", today)).toEqual({ from: "2026-11-29", to: today });
    expect(presetPeriod("30d", today)).toEqual({ from: "2026-11-06", to: today });
    expect(presetPeriod("month", today)).toEqual({ from: "2026-12-01", to: today });
    expect(presetPeriod("last-month", today)).toEqual({ from: "2026-11-01", to: "2026-11-30" });
    expect(presetPeriod("last-month", "2027-01-15")).toEqual({ from: "2026-12-01", to: "2026-12-31" });
  });

  it("reads the address, and falls back to this month for an impossible period", () => {
    const today = "2026-12-05";
    expect(reportPeriod({}, today)).toEqual({ from: "2026-12-01", to: today, preset: "month", invalid: false });
    expect(reportPeriod({ period: "7d" }, today).preset).toBe("7d");
    expect(reportPeriod({ from: "2026-01-01", to: "2026-12-31" }, today)).toEqual({
      from: "2026-01-01",
      to: "2026-12-31",
      preset: null,
      invalid: false,
    });
    for (const params of [
      { from: "2026-12-03", to: "2026-12-01" },
      { from: "2025-01-01", to: "2026-12-31" },
      { from: "2026-02-30", to: "2026-03-01" },
      { from: "2026-12-01" },
    ]) {
      expect(reportPeriod(params, today)).toMatchObject({ preset: "month", invalid: true });
    }
    expect(reportsHref({ preset: "30d" })).toBe("/admin/reports?period=30d");
    expect(reportsHref({ from: "2026-12-01", to: "2026-12-03" })).toBe("/admin/reports?from=2026-12-01&to=2026-12-03");
  });

  it("names the CSV as core does", () => {
    expect(csvFileName('attachment; filename="mirra-bao-cao-a_b.csv"', "x", "y")).toBe("mirra-bao-cao-a_b.csv");
    expect(csvFileName(null, "2026-12-01", "2026-12-03")).toBe("mirra-bao-cao-2026-12-01_2026-12-03.csv");
  });
});

describe("the reports A10 (C9 WADM-03)", () => {
  it("is the Admin's only", async () => {
    const core = fakeCore(signedInRoutes(STAFF));
    renderApp(<ReportsScreen period={PERIOD} />, core);

    expect(await screen.findByText(vi_.admin.adminOnly)).toBeInTheDocument();
    expect(core.count(SUMMARY)).toBe(0);
  });

  it("shows the sales of the period: cards, bars by day and status, top products", async () => {
    const core = fakeCore({ ...signedInRoutes(ADMIN), [SUMMARY]: () => json(200, reportSummary()) });
    renderApp(<ReportsScreen period={PERIOD} />, core);

    const revenue = (await screen.findByText(t.stats.revenue, { selector: "dt" })).parentElement!;
    expect(revenue).toHaveTextContent("1.640.000đ");
    expect(screen.getByText(t.stats.aov).parentElement).toHaveTextContent("820.000đ");
    expect(screen.getByText(t.stats.delivered).parentElement).toHaveTextContent("2");

    const days = within(screen.getByRole("list", { name: t.revenueByDay })).getAllByRole("listitem");
    expect(days).toHaveLength(3);
    expect(days[0]).toHaveTextContent("01/12: 995.000đ, 2 đơn");
    expect(days[1]).toHaveTextContent("02/12: 0đ, 1 đơn");

    const statuses = within(screen.getByRole("list", { name: t.ordersByStatus })).getAllByRole("listitem");
    // In the order of an order's life, whatever order core sent them in.
    expect(statuses.map((row) => row.textContent)).toEqual([
      `${vi_.orders.status.AWAITING_CONFIRMATION}1`,
      `${vi_.orders.status.DELIVERED}2`,
      `${vi_.orders.status.CANCELLED}1`,
    ]);

    const top = screen.getByRole("table", { name: t.topProducts });
    expect(within(top).getByRole("link", { name: "Linh Lan Dress" })).toHaveAttribute("href", "/products/linh-lan-dress");
    expect(within(top).getAllByRole("row")).toHaveLength(3);
    // The custom period has its own tab; the presets are links.
    expect(screen.getByRole("link", { name: t.presets["7d"] })).toHaveAttribute("href", "/admin/reports?period=7d");
    expect(screen.getByRole("link", { name: t.presets.custom })).toHaveAttribute("aria-current", "page");
  });

  it("shows the AI part: budget meter with its warning, costs, try-on, conversion", async () => {
    const core = fakeCore({ ...signedInRoutes(ADMIN), [SUMMARY]: () => json(200, reportSummary()) });
    renderApp(<ReportsScreen period={PERIOD} />, core);

    const meter = await screen.findByRole("meter", { name: t.budget });
    expect(meter).toHaveAttribute("aria-valuenow", "85");
    expect(screen.getAllByText(t.budgetWarning).length).toBeGreaterThan(0);
    const costs = within(screen.getByRole("list", { name: t.costByFeature })).getAllByRole("listitem");
    expect(costs[1]).toHaveTextContent(t.features.TRYON_IMAGE);
    expect(costs[1]).toHaveTextContent("4,50");
    const kinds = screen.getByRole("table", { name: t.tryonByKind });
    expect(within(kinds).getAllByRole("row")[1]).toHaveTextContent(`${t.jobKinds.IMAGE}121028`);
    expect(screen.getByText(t.rate).parentElement).toHaveTextContent("33,3");
    expect(screen.getByText(t.conversations).parentElement).toHaveTextContent("14");
  });

  it("says there is no AI data when ai-service did not answer", async () => {
    const core = fakeCore({
      ...signedInRoutes(ADMIN),
      [SUMMARY]: () => json(200, reportSummary({ ai: null, tryon_conversion: null, aov: null })),
    });
    renderApp(<ReportsScreen period={PERIOD} />, core);

    const ai = await screen.findByRole("region", { name: t.ai });
    expect(within(ai).getAllByText(t.noData)).toHaveLength(2);
    expect(screen.queryByRole("meter")).not.toBeInTheDocument();
    expect(screen.getByText(t.stats.aov).parentElement).toHaveTextContent("—");
  });

  it("checks a typed period before changing the address", async () => {
    const core = fakeCore({ ...signedInRoutes(ADMIN), [SUMMARY]: () => json(200, reportSummary()) });
    renderApp(<ReportsScreen period={PERIOD} />, core);

    const form = await screen.findByRole("form", { name: t.customPeriod });
    fireEvent.change(within(form).getByLabelText(t.from), { target: { value: "2026-12-10" } });
    fireEvent.click(within(form).getByRole("button", { name: t.apply }));
    expect(within(form).getByText(t.invalidPeriod.replace("{max}", "366"))).toBeInTheDocument();
    expect(navigation.push).not.toHaveBeenCalled();

    fireEvent.change(within(form).getByLabelText(t.from), { target: { value: "2026-11-20" } });
    fireEvent.click(within(form).getByRole("button", { name: t.apply }));
    expect(navigation.push).toHaveBeenCalledWith("/admin/reports?from=2026-11-20&to=2026-12-03");
  });

  it("downloads the CSV with the session and shows a refusal", async () => {
    let fail = true;
    const core = fakeCore({
      ...signedInRoutes(ADMIN),
      [SUMMARY]: () => json(200, reportSummary()),
      [EXPORT]: () => {
        if (fail) {
          fail = false;
          return problem(503, "INTERNAL_ERROR");
        }
        return new Response("﻿Doanh thu,1640000\n", {
          status: 200,
          headers: { "content-disposition": 'attachment; filename="mirra-bao-cao-2026-12-01_2026-12-03.csv"' },
        });
      },
    });
    const created = vi.fn((blob: Blob) => (blob ? "blob:report" : ""));
    URL.createObjectURL = created as typeof URL.createObjectURL;
    URL.revokeObjectURL = vi.fn();
    const clicks: HTMLAnchorElement[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicks.push(this);
    });
    renderApp(<ReportsScreen period={PERIOD} />, core);

    fireEvent.click(await screen.findByRole("button", { name: t.export }));
    expect(await screen.findByRole("alert")).toHaveTextContent(t.exportFailed);

    fireEvent.click(screen.getByRole("button", { name: t.export }));
    await waitFor(() => expect(clicks).toHaveLength(1));
    expect(clicks[0].download).toBe("mirra-bao-cao-2026-12-01_2026-12-03.csv");
    expect(clicks[0].href).toBe("blob:report");
    expect(created).toHaveBeenCalledOnce();
    const exports = core.calls.filter((call) => call.route === EXPORT);
    expect(exports.at(-1)?.token).toMatch(/^token-/);
    expect((exports.at(-1)?.init.headers as Record<string, string>).Accept).toBe("text/csv");
  });
});
