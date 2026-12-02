"use client";

import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { freeShipping } from "@/lib/cart/shipping";
import { formatShortVnd, formatVnd } from "@/lib/catalog/format";
import type { FreeRule } from "@/lib/catalog/settings";

/** How far the order is from free delivery (S05, S06); nothing when no rule is known. */
export function FreeShippingLine({
  subtotal,
  rules,
  scope = "order",
}: {
  subtotal: number;
  rules: FreeRule[] | null;
  /** `selected`: the lines chosen for checkout (S06). */
  scope?: "order" | "selected";
}) {
  const t = useTranslations("cart.free");
  const state = freeShipping(subtotal, rules);
  if (!state) return null;
  const b = (chunks: ReactNode) => <strong className="font-semibold">{chunks}</strong>;
  let text: ReactNode;
  switch (state.kind) {
    case "anywhereReached":
      text = t.rich("anywhereReached", { scope, amount: formatShortVnd(state.amount), b });
      break;
    case "withinReached":
      text = t.rich("withinReached", {
        scope,
        amount: formatShortVnd(state.amount),
        km: state.km,
        b,
      });
      break;
    case "toAnywhere":
      text = t.rich("toAnywhere", { amount: formatVnd(state.missing), b });
      break;
    case "toWithin":
      text = t.rich("toWithin", { amount: formatVnd(state.missing), km: state.km, b });
      break;
  }
  const reached = state.percent === 100;
  return (
    <div className="flex flex-col gap-2 text-caption">
      <p className="text-center">{text}</p>
      <div
        role="progressbar"
        aria-label={t("progress")}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={state.percent}
        className="h-1 bg-border"
      >
        <div
          className={reached ? "h-full bg-success" : "h-full bg-foreground"}
          style={{ width: `${state.percent}%` }}
        />
      </div>
      {state.kind === "toAnywhere" && state.within !== null ? (
        <p className="text-center text-muted">{t("withinToo", { km: state.within })}</p>
      ) : null}
    </div>
  );
}
