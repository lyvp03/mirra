import { useTranslations } from "next-intl";

export function PromoBar() {
  const t = useTranslations("shop");
  return <p className="bg-ai px-4 py-1.5 text-center text-micro">{t("promo")}</p>;
}
