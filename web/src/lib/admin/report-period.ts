// The period of A10 (UC26; plan C9 D16): Vietnam calendar days, 1 to 366 of them, both ends
// included. A preset lives in the address as `?period=`, any other period as `?from=&to=`. Plain
// functions, so the server page reads the address and the tests fix "today".

type Param = string | string[] | undefined;

export const PERIOD_PRESETS = ["7d", "30d", "month", "last-month"] as const;
export type PeriodPreset = (typeof PERIOD_PRESETS)[number];

export const MAX_REPORT_DAYS = 366;

export type ReportPeriod = {
  from: string;
  to: string;
  /** The preset it came from; null for a period typed by hand. */
  preset: PeriodPreset | null;
  /** True: the address asked for something impossible, the default is shown instead. */
  invalid: boolean;
};

const DAY_MS = 86_400_000;
const ISO = /^\d{4}-\d{2}-\d{2}$/;

/** Today in Vietnam (UTC+7, no daylight saving), as `YYYY-MM-DD`. */
export function vietnamToday(now: Date = new Date()): string {
  return new Date(now.getTime() + 7 * 3_600_000).toISOString().slice(0, 10);
}

const toTime = (day: string) => Date.parse(`${day}T00:00:00Z`);
const toDay = (time: number) => new Date(time).toISOString().slice(0, 10);

export function addDays(day: string, days: number): string {
  return toDay(toTime(day) + days * DAY_MS);
}

/** Days from `from` to `to`, both included; 0 when `to` is earlier. */
export function daysIn(from: string, to: string): number {
  return Math.max(0, Math.round((toTime(to) - toTime(from)) / DAY_MS) + 1);
}

function isDay(value: Param): value is string {
  return typeof value === "string" && ISO.test(value) && toDay(toTime(value)) === value;
}

export function presetPeriod(preset: PeriodPreset, today: string): { from: string; to: string } {
  const month = today.slice(0, 7);
  switch (preset) {
    case "7d":
      return { from: addDays(today, -6), to: today };
    case "30d":
      return { from: addDays(today, -29), to: today };
    case "month":
      return { from: `${month}-01`, to: today };
    case "last-month": {
      const lastDay = addDays(`${month}-01`, -1);
      return { from: `${lastDay.slice(0, 7)}-01`, to: lastDay };
    }
  }
}

export const DEFAULT_PRESET: PeriodPreset = "month";

/** The period an address asks for; this month when it asks for none or for an impossible one. */
export function reportPeriod(params: { period?: Param; from?: Param; to?: Param }, today: string): ReportPeriod {
  const preset = PERIOD_PRESETS.find((value) => value === params.period);
  if (preset) return { ...presetPeriod(preset, today), preset, invalid: false };
  if (params.from === undefined && params.to === undefined) {
    return { ...presetPeriod(DEFAULT_PRESET, today), preset: DEFAULT_PRESET, invalid: false };
  }
  if (isDay(params.from) && isDay(params.to)) {
    const days = daysIn(params.from, params.to);
    if (days >= 1 && days <= MAX_REPORT_DAYS) {
      return { from: params.from, to: params.to, preset: null, invalid: false };
    }
  }
  return { ...presetPeriod(DEFAULT_PRESET, today), preset: DEFAULT_PRESET, invalid: true };
}

export function reportsHref(period: { preset: PeriodPreset } | { from: string; to: string }): string {
  if ("preset" in period) return `/admin/reports?period=${period.preset}`;
  return `/admin/reports?from=${period.from}&to=${period.to}`;
}
