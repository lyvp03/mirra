import { useTranslations } from "next-intl";

import { CatalogLink } from "./catalog-link";

/** The title of a page section, with a way to everything in it. */
export function SectionHeader({ title, href }: { title: string; href?: string }) {
  const t = useTranslations("catalog");
  return (
    <div className="mb-4 flex items-baseline justify-between gap-4">
      <h2 className="text-subtitle md:text-section">{title}</h2>
      {href ? (
        <CatalogLink
          href={href}
          // Every section says "see all"; a screen reader hears of what.
          aria-label={t("viewAllOf", { title })}
          className="shrink-0 py-1 text-small underline underline-offset-4"
        >
          {t("viewAll")}
        </CatalogLink>
      ) : null}
    </div>
  );
}
