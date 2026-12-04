import { z } from "zod";

/** Orders from `minSubtotal` ship free within `maxKm` (`null`: any distance). */
export type FreeRule = { minSubtotal: number; maxKm: number | null };

export type ShopSettings = {
  /** `null`: core-api could not say. An empty list: nothing ships free. */
  freeRules: FreeRule[] | null;
  tryOnEnabled: boolean;
  /** How long a VietQR order waits for its payment (`order.payment_timeout_minutes`, B5 7-2). */
  paymentTimeoutMinutes: number;
};

/** B5 7-2 default: 15 minutes. */
export const DEFAULT_PAYMENT_TIMEOUT_MINUTES = 15;

export const UNKNOWN_SETTINGS: ShopSettings = {
  freeRules: null,
  tryOnEnabled: true,
  paymentTimeoutMinutes: DEFAULT_PAYMENT_TIMEOUT_MINUTES,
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
    paymentTimeoutMinutes:
      z.int().positive().safeParse(settings["order.payment_timeout_minutes"]).data ??
      DEFAULT_PAYMENT_TIMEOUT_MINUTES,
  };
}

/** The rule the promo bar announces: the one reached first; none when nothing ships free. */
export function announcedRule({ freeRules }: ShopSettings): FreeRule | null {
  return freeRules === null ? DEFAULT_FREE_RULE : (freeRules[0] ?? null);
}
