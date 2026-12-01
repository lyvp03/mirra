import { useTranslations } from "next-intl";

import { formatShortVnd } from "@/lib/catalog/format";
import { announcedRule, type ShopSettings } from "@/lib/catalog/settings";

/** Up to four items from 768 px; one shorter line on mobile. */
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
    <div className="flex min-h-7 items-center justify-center gap-4 bg-ai px-4 py-1 text-center text-micro font-medium md:justify-around">
      <p className="md:hidden">{rule ? t("short", { amount }) : t("returns")}</p>
      {items.map((item) => (
        <p key={item} className="hidden md:block">
          {item}
        </p>
      ))}
    </div>
  );
}
