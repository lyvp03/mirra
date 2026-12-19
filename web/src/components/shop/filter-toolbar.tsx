"use client";

import { ChevronDown, ListFilter } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, type ComponentProps, type Ref } from "react";

import type { Columns } from "@/lib/catalog/columns";
import { SORTS, type CatalogFilters, type Sort } from "@/lib/catalog/filters";
import { findFilterColor } from "@/lib/catalog/options";
import { cn } from "@/lib/utils";

export const SORT_KEYS = {
  "-created_at": "newest",
  price: "cheapest",
  "-price": "dearest",
} as const satisfies Record<Sort, string>;

const COLUMN_CHOICES: Columns[] = [4, 6];

/** The part of the filter drawer a button of the toolbar opens. */
export type FilterSection = "color" | "size" | "price";

function Chip({ active = false, className, ...props }: ComponentProps<"button"> & {
  active?: boolean;
}) {
  return (
    <button
      type="button"
      className={cn(
        "h-control items-center justify-center gap-1.5 border px-3 text-small whitespace-nowrap lg:h-control-sm",
        active ? "border-foreground bg-foreground text-white" : "border-border hover:border-muted",
        className ?? "inline-flex",
      )}
      {...props}
    />
  );
}

type FilterToolbarProps = {
  filters: CatalogFilters;
  total: number;
  /** How many filters are on, shown on the mobile button. */
  active: number;
  showTryOn: boolean;
  columns: Columns;
  onColumns: (columns: Columns) => void;
  /** Opens the drawer, at a section if one is named. */
  onOpen: (section?: FilterSection) => void;
  onChange: (filters: CatalogFilters) => void;
  allFiltersRef?: Ref<HTMLButtonElement>;
};

/** Filters, the number of products, the grid and the order, above a product list. */
export function FilterToolbar({
  filters,
  total,
  active,
  showTryOn,
  columns,
  onColumns,
  onOpen,
  onChange,
  allFiltersRef,
}: FilterToolbarProps) {
  const t = useTranslations("list");
  const colors = useTranslations("colors");
  const sortId = useId();

  const color = filters.color ? findFilterColor(filters.color) : undefined;
  const priced = filters.priceMin !== null || filters.priceMax !== null;
  // A button that opens a part of the drawer; on mobile the one "Filter" button does.
  const opener = (section: FilterSection, label: string, on: boolean) => (
    <Chip
      active={on}
      aria-haspopup="dialog"
      className="hidden md:inline-flex"
      onClick={() => onOpen(section)}
    >
      {label}
      <ChevronDown aria-hidden className="size-4" />
    </Chip>
  );

  return (
    <div
      role="group"
      aria-label={t("toolbar")}
      className="flex flex-wrap items-center gap-2 border-y border-border py-2.5"
    >
      {opener(
        "color",
        filters.color
          ? t("colorChosen", { color: color ? colors(color.key) : filters.color })
          : t("color"),
        filters.color !== null,
      )}
      {opener(
        "size",
        filters.size ? t("sizeChosen", { size: filters.size }) : t("size"),
        filters.size !== null,
      )}
      {opener("price", t("price"), priced)}
      <Chip
        active={filters.onSale}
        aria-pressed={filters.onSale}
        className="hidden md:inline-flex"
        onClick={() => onChange({ ...filters, onSale: !filters.onSale })}
      >
        {t("onSale")}
      </Chip>
      {showTryOn ? (
        <Chip
          active={filters.tryOn}
          aria-pressed={filters.tryOn}
          className="hidden md:inline-flex"
          onClick={() => onChange({ ...filters, tryOn: !filters.tryOn })}
        >
          {t("tryOn")}
        </Chip>
      ) : null}
      <Chip
        ref={allFiltersRef}
        aria-haspopup="dialog"
        className="inline-flex flex-1 md:flex-none"
        onClick={() => onOpen()}
      >
        <ListFilter aria-hidden className="size-4" />
        <span className="md:hidden">
          {active ? t("filterCount", { count: active }) : t("filter")}
        </span>
        <span className="hidden md:inline">{t("allFilters")}</span>
      </Chip>

      <p
        aria-live="polite"
        className="order-last w-full text-small text-muted md:order-none md:ml-auto md:w-auto"
      >
        {t("count", { count: total })}
      </p>
      <div role="group" aria-label={t("columns")} className="hidden gap-1 page-xl:flex">
        {COLUMN_CHOICES.map((choice) => (
          <Chip
            key={choice}
            active={choice === columns}
            aria-pressed={choice === columns}
            aria-label={t("columnCount", { count: choice })}
            onClick={() => onColumns(choice)}
          >
            {choice}
          </Chip>
        ))}
      </div>
      <div className="flex h-control flex-1 items-center border border-border pl-3 text-small hover:border-muted md:flex-none lg:h-control-sm">
        <label htmlFor={sortId} className="sr-only md:not-sr-only md:whitespace-nowrap">
          {t("sortLabel")}
        </label>
        <select
          id={sortId}
          value={filters.sort}
          onChange={(event) => onChange({ ...filters, sort: event.target.value as Sort })}
          className="h-full w-full cursor-pointer bg-background pr-2 pl-1 md:w-auto"
        >
          {SORTS.map((sort) => (
            <option key={sort} value={sort}>
              {t(`sortOptions.${SORT_KEYS[sort]}`)}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
