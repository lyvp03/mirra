import { useTranslations } from "next-intl";

import { formatShortVnd } from "@/lib/catalog/format";
import { announcedRule, type ShopSettings } from "@/lib/catalog/settings";

/**
 * Up to four promises as running text (ADR 0034). The line is there twice and each copy moves by
 * its own width, so the second takes the place of the first and no gap shows. It stops under the
 * pointer, on focus and while a finger is held on it. It also runs where the system asks for less motion: Windows sets that whenever its own
 * animations are off, and the owner's bar stood still there.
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
          className="flex min-w-full shrink-0 animate-[promo-run_30s_linear_infinite] items-center justify-around group-hover:[animation-play-state:paused] group-focus-within:[animation-play-state:paused] group-active:[animation-play-state:paused]"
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
