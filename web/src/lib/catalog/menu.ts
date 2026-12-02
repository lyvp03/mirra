import { NO_FILTERS, type CatalogFilters } from "./filters";
import type { Category } from "./schemas";

export type MenuEntry =
  /** "Áo": one entry for the categories of the TOP slot (ADR 0016). */
  | { kind: "tops"; slugs: string[]; categories: Category[] }
  | { kind: "category"; category: Category };

/** The categories as the header lists them, in the order the API gives. */
export function categoryMenu(categories: Category[]): MenuEntry[] {
  const tops = categories.filter((category) => category.slot === "TOP");
  return categories.flatMap((category): MenuEntry[] => {
    if (category.slot !== "TOP") return [{ kind: "category", category }];
    if (category !== tops[0]) return [];
    return [{ kind: "tops", slugs: tops.map((top) => top.slug), categories: tops }];
  });
}

export type ListSubject =
  | { kind: "search"; q: string }
  | { kind: "category"; name: string }
  | { kind: "tops" }
  | { kind: "sale" }
  | { kind: "all" };

/** True when the chosen categories are one page of the menu: one category, or "Áo". */
export function isMenuPage(filters: CatalogFilters, categories: Category[]): boolean {
  const chosen = filters.categories;
  if (chosen.length === 1) return categories.some((category) => category.slug === chosen[0]);
  const tops = categories.filter((category) => category.slot === "TOP");
  return (
    tops.length > 1 &&
    chosen.length === tops.length &&
    tops.every((top) => chosen.includes(top.slug))
  );
}

/** True on the "Sale" page of the menu: everything on sale, narrowed by nothing else of it. */
export function isSalePage(filters: CatalogFilters): boolean {
  return filters.onSale && !filters.q && filters.categories.length === 0;
}

/** What removing all filters leaves: the search words, the order and the page of the menu. */
export function clearedFilters(
  filters: CatalogFilters,
  categories: Category[],
): CatalogFilters {
  return {
    ...NO_FILTERS,
    q: filters.q,
    sort: filters.sort,
    categories: isMenuPage(filters, categories) ? filters.categories : [],
    onSale: isSalePage(filters),
  };
}

/** What a list page is about, for its heading. */
export function listSubject(filters: CatalogFilters, categories: Category[]): ListSubject {
  if (filters.q) return { kind: "search", q: filters.q };
  if (isMenuPage(filters, categories)) {
    if (filters.categories.length > 1) return { kind: "tops" };
    const chosen = categories.find((category) => category.slug === filters.categories[0]);
    if (chosen) return { kind: "category", name: chosen.name };
  }
  if (isSalePage(filters)) return { kind: "sale" };
  return { kind: "all" };
}
