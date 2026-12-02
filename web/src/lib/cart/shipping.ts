// The free-delivery line of S05 and S06 (plan C4 rule 11). The distance is known only at checkout,
// so the progress is towards the rule that holds at any distance; a rule with a distance is only
// named.
import type { FreeRule } from "@/lib/catalog/settings";

export type FreeShipping =
  /** The rule at any distance is reached. */
  | { kind: "anywhereReached"; amount: number; percent: 100 }
  /** The only rules have a distance, and the first is reached. */
  | { kind: "withinReached"; amount: number; km: number; percent: 100 }
  /** `missing` more reaches the rule at any distance; `within` is a rule with a distance already reached. */
  | { kind: "toAnywhere"; missing: number; percent: number; within: number | null }
  | { kind: "toWithin"; missing: number; km: number; percent: number };

const percentOf = (subtotal: number, goal: number) =>
  goal <= 0 ? 100 : Math.min(100, Math.floor((subtotal / goal) * 100));

/** Nothing when the rules are unknown or nothing ships free. */
export function freeShipping(subtotal: number, rules: FreeRule[] | null): FreeShipping | null {
  if (!rules?.length) return null;
  const sorted = [...rules].sort((a, b) => a.minSubtotal - b.minSubtotal);
  const anywhere = sorted.find((rule) => rule.maxKm === null);
  const near = sorted.find(
    (rule) => rule.maxKm !== null && (!anywhere || rule.minSubtotal < anywhere.minSubtotal),
  );
  if (anywhere) {
    if (subtotal >= anywhere.minSubtotal) {
      return { kind: "anywhereReached", amount: anywhere.minSubtotal, percent: 100 };
    }
    const reached = near && subtotal >= near.minSubtotal ? near.maxKm : null;
    return {
      kind: "toAnywhere",
      missing: anywhere.minSubtotal - subtotal,
      percent: percentOf(subtotal, anywhere.minSubtotal),
      within: reached,
    };
  }
  if (!near || near.maxKm === null) return null;
  if (subtotal >= near.minSubtotal) {
    return { kind: "withinReached", amount: near.minSubtotal, km: near.maxKm, percent: 100 };
  }
  return {
    kind: "toWithin",
    missing: near.minSubtotal - subtotal,
    km: near.maxKm,
    percent: percentOf(subtotal, near.minSubtotal),
  };
}
