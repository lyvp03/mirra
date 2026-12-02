"use client";

import { useTranslations } from "next-intl";

import { useCart } from "@/lib/cart/context";

/** Lines of the browser's cart the merge after sign-in left out (UC06.3, ADR 0021). */
export function SkippedNotice() {
  const t = useTranslations("cart");
  const { skipped, dismissSkipped } = useCart();
  if (!skipped) return null;
  return (
    <div role="status" className="flex flex-wrap items-center gap-x-4 gap-y-1 bg-info-soft px-4 py-3 text-small text-info">
      <p className="flex-1">{t("skipped", { count: skipped })}</p>
      <button type="button" className="underline underline-offset-4" onClick={dismissSkipped}>
        {t("dismiss")}
      </button>
    </div>
  );
}
