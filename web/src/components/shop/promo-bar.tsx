import { useTranslations } from "next-intl";

const ITEMS = ["delivery", "freeShipping", "returns", "tryOn"] as const;

/** Four items from 768 px; one shorter line on mobile. */
export function PromoBar() {
  const t = useTranslations("shop.promo");
  return (
    <div className="flex min-h-7 items-center justify-center gap-4 bg-ai px-4 py-1 text-center text-micro font-medium md:justify-around">
      <p className="md:hidden">{t("short")}</p>
      {ITEMS.map((item) => (
        <p key={item} className="hidden md:block">
          {t(item)}
        </p>
      ))}
    </div>
  );
}
