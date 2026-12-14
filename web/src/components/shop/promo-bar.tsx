import { useTranslations } from "next-intl";

import { formatShortVnd } from "@/lib/catalog/format";
import { announcedRule, type ShopSettings } from "@/lib/catalog/settings";
import { cn } from "@/lib/utils";

/**
 * Up to four promises as running text (ADR 0034). The line is there twice and each copy moves by
 * its own width, so the second takes the place of the first and no gap shows. It stops under the
 * pointer, and stands still for a visitor who asked for less motion.
 */
export function PromoBar({ settings }: { settings: ShopSettings }) {
  const t = useTranslations("shop.promo");
  const rule = announcedRule(settings);
  const amount = rule ? formatShortVnd(rule.minSubtotal) : "";
  const items = [
    t("delivery"),
    rule &&
      (rule.maxKm === null
        ? t("freeShippingAnywhere", { amount })
        : t("freeShipping", { amount, km: rule.maxKm })),
    t("returns"),
    settings.tryOnEnabled && t("tryOn"),
  ].filter((item): item is string => Boolean(item));
  return (
    <div className="group flex min-h-7 items-center overflow-hidden bg-ai py-1 text-micro font-medium">
      {[false, true].map((copy) => (
        <div
          key={String(copy)}
          // The copy only fills the gap for the eye: a screen reader hears each promise once.
          aria-hidden={copy || undefined}
          className={cn(
            "flex min-w-full shrink-0 animate-[promo-run_30s_linear_infinite] items-center justify-around group-hover:[animation-play-state:paused]",
            // Standing still, the line has the width of the bar and wraps on a narrow screen.
            "motion-reduce:w-full motion-reduce:shrink motion-reduce:animate-none motion-reduce:flex-wrap motion-reduce:justify-center md:motion-reduce:justify-around",
            copy && "motion-reduce:hidden",
          )}
        >
          {items.map((item) => (
            <p key={item} className="px-6 whitespace-nowrap">
              {item}
            </p>
          ))}
        </div>
      ))}
    </div>
  );
}
