import { useTranslations } from "next-intl";

import { CatalogLink } from "./catalog-link";

export type Crumb = { label: string; href?: string };

/** Where the page is; a crumb without an address is the page itself. */
export function Breadcrumb({ crumbs }: { crumbs: Crumb[] }) {
  const t = useTranslations("catalog");
  return (
    <nav aria-label={t("breadcrumb")} className="text-small text-muted">
      <ol className="flex flex-wrap items-center gap-x-2">
        {crumbs.map((crumb, index) => (
          <li key={`${index}-${crumb.label}`} className="flex min-w-0 items-center gap-x-2">
            {index > 0 ? <span aria-hidden>—</span> : null}
            {crumb.href ? (
              <CatalogLink
                href={crumb.href}
                className="min-w-0 py-2.5 wrap-anywhere hover:text-foreground"
              >
                {crumb.label}
              </CatalogLink>
            ) : (
              <span aria-current="page" className="min-w-0 py-2.5 wrap-anywhere text-foreground">
                {crumb.label}
              </span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
