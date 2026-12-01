// What the product list shows lives in its address, so it can be shared and the back button
// works. The names are those of `GET /products` (B5 3-2, ADR 0016).

export const SORTS = ["-created_at", "price", "-price"] as const;
export type Sort = (typeof SORTS)[number];

export const DEFAULT_SORT: Sort = "-created_at";

/** Cards added by each "load more": whole rows at 2, 3, 4 and 6 columns. */
export const PAGE_SIZE = 24;
/** The largest request: a multiple of PAGE_SIZE under the API's limit of 100. */
export const CHUNK_SIZE = 96;
const MAX_PAGE = 100;
/** The longest `category` value core-api reads. */
const MAX_CATEGORY_TEXT = 500;

export type CatalogFilters = {
  q: string;
  /** Any of them (ADR 0016). */
  categories: string[];
  color: string | null;
  size: string | null;
  priceMin: number | null;
  priceMax: number | null;
  inStock: boolean;
  onSale: boolean;
  tryOn: boolean;
  sort: Sort;
  /** How many pages of PAGE_SIZE are shown. */
  page: number;
};

export const NO_FILTERS: CatalogFilters = {
  q: "",
  categories: [],
  color: null,
  size: null,
  priceMin: null,
  priceMax: null,
  inStock: false,
  onSale: false,
  tryOn: false,
  sort: DEFAULT_SORT,
  page: 1,
};

type Params = Record<string, string | string[] | undefined>;

/** An address can hold anything: what the API would refuse is cut or left out. */
export function parseFilters(params: Params): CatalogFilters {
  const one = (name: string) => {
    const value = params[name];
    const first = (Array.isArray(value) ? value[0] : value) ?? "";
    return first.replaceAll("\u0000", "").trim(); // the database cannot hold a NUL
  };
  const price = (name: string) => (/^\d{1,9}$/.test(one(name)) ? Number(one(name)) : null);
  const text = (name: string, longest: number) => one(name).slice(0, longest) || null;

  const priceMin = price("price_min");
  const priceMax = price("price_max");
  const page = /^\d{1,6}$/.test(one("page")) ? Number(one("page")) : 1;
  const categories = one("category")
    .split(",")
    .map((slug) => slug.trim())
    .filter((slug) => /^[a-z0-9-]{1,80}$/.test(slug));
  const slugs = [...new Set(categories)];
  while (slugs.join(",").length > MAX_CATEGORY_TEXT) slugs.pop();

  return {
    q: one("q").slice(0, 100),
    categories: slugs,
    color: text("color", 50),
    size: text("size", 10),
    priceMin,
    priceMax: priceMin !== null && priceMax !== null && priceMax < priceMin ? null : priceMax,
    inStock: one("in_stock") === "true",
    onSale: one("on_sale") === "true",
    tryOn: one("try_on") === "true",
    sort: SORTS.find((sort) => sort === one("sort")) ?? DEFAULT_SORT,
    page: Math.min(Math.max(page, 1), MAX_PAGE),
  };
}

function filterParams(filters: CatalogFilters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.categories.length) params.set("category", filters.categories.join(","));
  if (filters.color) params.set("color", filters.color);
  if (filters.size) params.set("size", filters.size);
  if (filters.priceMin !== null) params.set("price_min", String(filters.priceMin));
  if (filters.priceMax !== null) params.set("price_max", String(filters.priceMax));
  if (filters.inStock) params.set("in_stock", "true");
  if (filters.onSale) params.set("on_sale", "true");
  if (filters.tryOn) params.set("try_on", "true");
  if (filters.sort !== DEFAULT_SORT) params.set("sort", filters.sort);
  return params;
}

// Commas separate the categories and read better unescaped.
const encode = (params: URLSearchParams) => params.toString().replaceAll("%2C", ",");

/** The address of a list; defaults are not written. */
export function listHref(filters: Partial<CatalogFilters> = {}): string {
  const all = { ...NO_FILTERS, ...filters };
  const params = filterParams(all);
  if (all.page > 1) params.set("page", String(all.page));
  const query = encode(params);
  return query ? `/products?${query}` : "/products";
}

/** The query of `GET /products` for one request. */
export function apiQuery(filters: CatalogFilters, page: number, pageSize: number): string {
  const params = filterParams(filters);
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  return encode(params);
}
