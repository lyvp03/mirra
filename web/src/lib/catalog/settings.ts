import { z } from "zod";

/** Orders from `minSubtotal` ship free within `maxKm` (`null`: any distance). */
export type FreeRule = { minSubtotal: number; maxKm: number | null };

export type ShopSettings = {
  /** `null`: core-api could not say. An empty list: nothing ships free. */
  freeRules: FreeRule[] | null;
  tryOnEnabled: boolean;
  /** The try-on limits and texts the screens quote (B5 7-2, plan C10 section 5). */
  tryOn: TryOnSettings;
  /** How long a VietQR order waits for its payment (`order.payment_timeout_minutes`, B5 7-2). */
  paymentTimeoutMinutes: number;
  /** The shop's contact channels (ADR 0046); `null`: core-api could not say. */
  support: SupportChannels | null;
};

/** `support.*` (ADR 0046): an empty text is a channel the shop has not set. */
export type SupportChannels = {
  phone: string;
  /** A phone number or an `https://zalo.me/...` link. */
  zalo: string;
  email: string;
  /** One line, such as "8:00–21:00 hằng ngày". */
  hours: string;
};

export const NO_SUPPORT_CHANNELS: SupportChannels = { phone: "", zalo: "", email: "", hours: "" };

export type TryOnSettings = {
  webcamEnabled: boolean;
  dailyImageQuota: number;
  dailyVideoQuota: number;
  /** `tryon.terms_version`; ai-service says the version in force, this is a hint only. */
  termsVersion: string | null;
  /** How long photos and results are kept (UC30), quoted by the consent text. */
  retentionDays: number;
  webcamSessionSeconds: number;
  webcamDailySessions: number;
};

/** B5 7-2 defaults. */
export const DEFAULT_TRYON_SETTINGS: TryOnSettings = {
  webcamEnabled: true,
  dailyImageQuota: 5,
  dailyVideoQuota: 2,
  termsVersion: null,
  retentionDays: 30,
  webcamSessionSeconds: 20,
  webcamDailySessions: 1,
};

/** B5 7-2 default: 15 minutes. */
export const DEFAULT_PAYMENT_TIMEOUT_MINUTES = 15;

export const UNKNOWN_SETTINGS: ShopSettings = {
  freeRules: null,
  tryOnEnabled: true,
  tryOn: DEFAULT_TRYON_SETTINGS,
  paymentTimeoutMinutes: DEFAULT_PAYMENT_TIMEOUT_MINUTES,
  support: null,
};

/** The rule the shop announced before it could read its settings (B5 7-2 default). */
export const DEFAULT_FREE_RULE: FreeRule = { minSubtotal: 499_000, maxKm: 30 };

const freeRulesSchema = z.array(
  z.object({
    min_subtotal: z.int().nonnegative(),
    max_km: z.number().positive().nullable(),
  }),
);

/** Reads the public settings the web needs (B5 7-2); a missing or odd value stays unknown. */
export function readSettings(settings: Record<string, unknown>): ShopSettings {
  const rules = freeRulesSchema.safeParse(settings["shipping.free_rules"]);
  return {
    freeRules: rules.success
      ? rules.data
          .map((rule) => ({ minSubtotal: rule.min_subtotal, maxKm: rule.max_km }))
          .sort((a, b) => a.minSubtotal - b.minSubtotal)
      : null,
    tryOnEnabled: settings["tryon.enabled"] !== false,
    tryOn: readTryOn(settings),
    paymentTimeoutMinutes:
      z.int().positive().safeParse(settings["order.payment_timeout_minutes"]).data ??
      DEFAULT_PAYMENT_TIMEOUT_MINUTES,
    support: readSupport(settings),
  };
}

/** A missing or odd channel is one the shop has not set. */
function readSupport(settings: Record<string, unknown>): SupportChannels {
  const channel = (key: keyof SupportChannels) =>
    z.string().safeParse(settings[`support.${key}`]).data?.trim() ?? "";
  return { phone: channel("phone"), zalo: channel("zalo"), email: channel("email"), hours: channel("hours") };
}

const whole = (value: unknown, fallback: number, min = 0) =>
  z.int().min(min).safeParse(value).data ?? fallback;

function readTryOn(settings: Record<string, unknown>): TryOnSettings {
  const d = DEFAULT_TRYON_SETTINGS;
  return {
    webcamEnabled: settings["webcam.enabled"] !== false,
    dailyImageQuota: whole(settings["tryon.daily_image_quota"], d.dailyImageQuota),
    dailyVideoQuota: whole(settings["tryon.daily_video_quota"], d.dailyVideoQuota),
    termsVersion: z.string().min(1).safeParse(settings["tryon.terms_version"]).data ?? null,
    retentionDays: whole(settings["photo.retention_days"], d.retentionDays, 1),
    webcamSessionSeconds: whole(settings["webcam.session_seconds"], d.webcamSessionSeconds, 1),
    webcamDailySessions: whole(settings["webcam.daily_sessions"], d.webcamDailySessions),
  };
}

/** The rule the promo bar announces: the one reached first; none when nothing ships free. */
export function announcedRule({ freeRules }: ShopSettings): FreeRule | null {
  return freeRules === null ? DEFAULT_FREE_RULE : (freeRules[0] ?? null);
}
