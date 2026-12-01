import { useTranslations } from "next-intl";

export function Footer() {
  const t = useTranslations("shop");
  return (
    <footer className="mt-16 border-t border-border bg-surface">
      <div className="container-page py-8 text-small text-muted">
        <p className="font-logo text-section text-wine">Mirra</p>
        <p>{t("tagline")}</p>
      </div>
    </footer>
  );
}
