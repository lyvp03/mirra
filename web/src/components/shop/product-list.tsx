"use client";

import { X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useRef, useState, useTransition, type MouseEvent, type ReactNode } from "react";

import { AskMirra } from "@/components/chat/ask-mirra";
import { Button } from "@/components/ui/button";
import { setColumns, useColumns } from "@/lib/catalog/columns";
import { listHref, type CatalogFilters } from "@/lib/catalog/filters";
import { formatVnd } from "@/lib/catalog/format";
import { clearedFilters, isMenuPage, isSalePage } from "@/lib/catalog/menu";
import { findFilterColor } from "@/lib/catalog/options";
import type { Category } from "@/lib/catalog/schemas";
import { cn } from "@/lib/utils";

import { CatalogLink } from "./catalog-link";
import { FilterDrawer } from "./filter-drawer";
import { FilterToolbar, type FilterSection } from "./filter-toolbar";

type Applied = { key: string; label: string; without: Partial<CatalogFilters> };

/** The filters that are on, each with the change that takes it off. */
function useApplied(filters: CatalogFilters, categories: Category[]): Applied[] {
  const t = useTranslations("list");
  const colors = useTranslations("colors");
  const { color, size, priceMin, priceMax } = filters;
  const applied: Applied[] = [];

  // The category a menu page is about is its heading, not a filter to take off.
  if (!isMenuPage(filters, categories)) {
    for (const slug of filters.categories) {
      applied.push({
        key: `category-${slug}`,
        label: categories.find((category) => category.slug === slug)?.name ?? slug,
        without: { categories: filters.categories.filter((other) => other !== slug) },
      });
    }
  }
  if (color) {
    const known = findFilterColor(color);
    applied.push({
      key: "color",
      label: t("colorChosen", { color: known ? colors(known.key) : color }),
      without: { color: null },
    });
  }
  if (size) applied.push({ key: "size", label: t("sizeChosen", { size }), without: { size: null } });
  if (priceMin !== null || priceMax !== null) {
    const min = formatVnd(priceMin ?? 0);
    const max = formatVnd(priceMax ?? 0);
    applied.push({
      key: "price",
      label:
        priceMin === null
          ? t("priceTo", { max })
          : priceMax === null
            ? t("priceFrom", { min })
            : t("priceBetween", { min, max }),
      without: { priceMin: null, priceMax: null },
    });
  }
  for (const key of ["inStock", "onSale", "tryOn"] as const) {
    // "On sale" is the heading of the sale page, as a category is of its own.
    if (key === "onSale" && isSalePage(filters)) continue;
    if (filters[key]) applied.push({ key, label: t(key), without: { [key]: false } });
  }
  return applied;
}

type ProductListProps = {
  filters: CatalogFilters;
  categories: Category[];
  /** All the products that match, and how many of them are shown. */
  total: number;
  shown: number;
  showTryOn: boolean;
  /** The grid, rendered on the server. */
  children: ReactNode;
};

/**
 * Screen S02 around its grid. Every choice goes into the address, and the server renders the
 * new list; the old one stays, dimmed, until then.
 */
export function ProductList({
  filters,
  categories,
  total,
  shown,
  showTryOn,
  children,
}: ProductListProps) {
  const t = useTranslations("list");
  const router = useRouter();
  const columns = useColumns();
  const [pending, startTransition] = useTransition();
  const [draft, setDraft] = useState<CatalogFilters | null>(null);
  const [section, setSection] = useState<FilterSection>();
  const allFilters = useRef<HTMLButtonElement>(null);
  const applied = useApplied(filters, categories);

  // Changed filters start again at the first page.
  const show = (next: CatalogFilters) =>
    startTransition(() => router.push(listHref({ ...next, page: 1 }), { scroll: false }));
  const cleared = clearedFilters(filters, categories);
  const remove = (next: CatalogFilters) => {
    allFilters.current?.focus(); // the button that was pressed is about to disappear
    show(next);
  };

  const nextPage = listHref({ ...filters, page: filters.page + 1 });
  const loadMore = (event: MouseEvent) => {
    // A new tab or window is left to the browser.
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    // Replaced, not pushed: "back" leaves the list, and returning finds it as long as it was.
    startTransition(() => router.replace(nextPage, { scroll: false }));
  };

  return (
    <div className="group/list" data-columns={columns}>
      <FilterToolbar
        filters={filters}
        total={total}
        active={applied.length}
        showTryOn={showTryOn}
        columns={columns}
        onColumns={setColumns}
        onOpen={(opened) => {
          setSection(opened);
          setDraft(filters);
        }}
        onChange={show}
        allFiltersRef={allFilters}
      />
      <FilterDrawer
        draft={draft}
        section={section}
        categories={categories}
        showTryOn={showTryOn}
        onDraft={setDraft}
        onApply={show}
        cleared={cleared}
      />

      {applied.length ? (
        <div className="flex flex-wrap items-center gap-2 pt-4 text-small">
          <p className="text-muted">{t("applied")}</p>
          <ul className="flex flex-wrap gap-2">
            {applied.map(({ key, label, without }) => (
              <li key={key}>
                <button
                  type="button"
                  aria-label={t("remove", { name: label })}
                  onClick={() => remove({ ...filters, ...without })}
                  className="inline-flex h-9 items-center gap-2 bg-foreground px-2.5 text-white"
                >
                  {label}
                  <X aria-hidden className="size-4" />
                </button>
              </li>
            ))}
          </ul>
          <Button
            variant="link"
            size="sm"
            className="px-1 text-foreground underline"
            onClick={() => remove(cleared)}
          >
            {t("clearAll")}
          </Button>
        </div>
      ) : null}

      <div aria-busy={pending} className={cn("pt-4 transition-opacity", pending && "opacity-60")}>
        {total === 0 ? (
          <EmptyList
            filters={filters}
            categories={categories}
            onClear={applied.length ? () => remove(cleared) : undefined}
          />
        ) : (
          children
        )}
      </div>

      {shown < total ? (
        <div className="mt-8 flex flex-col items-center gap-3">
          <p className="text-small text-muted">{t("seen", { shown, total })}</p>
          <div aria-hidden className="h-1 w-60 bg-border">
            <div className="h-full bg-foreground" style={{ width: `${(shown / total) * 100}%` }} />
          </div>
          <Button asChild variant="outline" className="w-full md:w-auto">
            <CatalogLink href={nextPage} replace scroll={false} onClick={loadMore}>
              {t("more")}
            </CatalogLink>
          </Button>
        </div>
      ) : null}
    </div>
  );
}

/** UC05 1a: nothing found, with the ways on. */
function EmptyList({
  filters,
  categories,
  onClear,
}: {
  filters: CatalogFilters;
  categories: Category[];
  onClear?: () => void;
}) {
  const t = useTranslations("list.empty");
  const onSale = isSalePage(filters);
  const text = onClear
    ? t("filtered")
    : filters.q
      ? t("search", { q: filters.q })
      : filters.categories.length
        ? t("category")
        : onSale
          ? t("sale")
          : t("catalog");
  const narrowed = filters.q || filters.categories.length || onSale;
  return (
    <div className="border border-border px-4 py-12 text-center">
      <h2 className="text-subtitle">{t("title")}</h2>
      <p className="mx-auto mt-2 max-w-xl text-small wrap-anywhere text-muted">{text}</p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        {onClear ? <Button onClick={onClear}>{t("clear")}</Button> : null}
        {narrowed ? (
          <Button asChild variant="outline">
            <CatalogLink href="/products">{t("viewAll")}</CatalogLink>
          </Button>
        ) : null}
      </div>
      <AskMirra text={t("ask")} className="mx-auto mt-6 max-w-md items-center" />
      {filters.q && categories.length ? (
        <ul className="mt-6 flex flex-wrap justify-center gap-x-4 text-small">
          {categories.map((category) => (
            <li key={category.slug}>
              <CatalogLink
                href={listHref({ categories: [category.slug] })}
                className="inline-block py-1 underline underline-offset-4"
              >
                {category.name}
              </CatalogLink>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
