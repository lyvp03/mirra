// The periods of the dashboard (ADR 0052), in Vietnam days up to and including today, and the one
// of the same length just before, which the change in percent is measured against.
import { addDays } from "./report-period";

export const DASHBOARD_PERIODS = ["today", "7d", "30d"] as const;
export type DashboardPeriod = (typeof DASHBOARD_PERIODS)[number];
export type DayRange = { from: string; to: string };

const DEFAULT_PERIOD: DashboardPeriod = "30d";
const DAYS: Record<DashboardPeriod, number> = { today: 1, "7d": 7, "30d": 30 };

/** `?period=`; 30 days when the address names none or an unknown one. */
export function dashboardPeriod(value: string | string[] | undefined): DashboardPeriod {
  return DASHBOARD_PERIODS.find((period) => period === value) ?? DEFAULT_PERIOD;
}

export function dashboardHref(period: DashboardPeriod): string {
  return period === DEFAULT_PERIOD ? "/admin" : `/admin?period=${period}`;
}

export function periodRange(period: DashboardPeriod, today: string): DayRange {
  return { from: addDays(today, 1 - DAYS[period]), to: today };
}

export function previousRange(period: DashboardPeriod, today: string): DayRange {
  return { from: addDays(today, 1 - 2 * DAYS[period]), to: addDays(today, -DAYS[period]) };
}

/** The change from `before` to `now` as a ratio; null when there is nothing to compare with. */
export function change(now: number | null, before: number | null): number | null {
  return now === null || !before ? null : (now - before) / before;
}
