import { useTranslations } from "next-intl";

import { CatalogLink } from "./catalog-link";
import { LanguageSwitch } from "./language-switch";

const HEADING = "mb-3 text-caption font-semibold tracking-wider uppercase";
const SUPPORT = [
  { key: "faqLink", href: "/faq" },
  { key: "policiesLink", href: "/faq#policies" },
] as const;

// Link columns join with their pages (roadmap C3 and later).
export function Footer() {
  const t = useTranslations("shop");
  const language = useTranslations("language");
  return (
    <footer>
      <div className="container-page pt-12 pb-2">
        <p className="max-w-180 text-title-mobile font-medium md:text-title">{t("slogan")}</p>
      </div>
      <div className="mt-2 border-t border-border">
        <div className="container-page grid gap-6 py-6 md:grid-cols-[2fr_1fr_1fr_1fr] md:py-9">
          <div>
            <p className="font-logo text-section font-bold text-wine">Mirra</p>
            <p className="mt-3 text-small">{t("tagline")}</p>
          </div>
          <div>
            <h2 className={HEADING}>{t("support")}</h2>
            <ul>
              {SUPPORT.map(({ key, href }) => (
                <li key={key}>
                  <CatalogLink
                    href={href}
                    className="inline-block py-1 text-small underline-offset-4 hover:underline"
                  >
                    {t(key)}
                  </CatalogLink>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h2 className={HEADING}>{t("contact")}</h2>
            <p className="text-small">{t("warehouse")}</p>
          </div>
          <div>
            <h2 className={HEADING}>{language("label")}</h2>
            <LanguageSwitch />
          </div>
        </div>
      </div>
      <div className="border-t border-border">
        <p className="container-page pt-4 pb-6 text-caption text-muted">{t("copyright")}</p>
      </div>
    </footer>
  );
}
