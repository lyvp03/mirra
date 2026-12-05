// The catalog as server rendering reads it: public answers only, never with a session
// (B5 2-1). `cache` asks once per page request; nothing is kept between requests, so prices
// and stock are never stale.
import { headers } from "next/headers";
import { unstable_rethrow } from "next/navigation";
import { cache } from "react";
import type { z } from "zod";

import { coreApi } from "@/lib/api";
import { reviewPageSchema, REVIEWS_PAGE_SIZE } from "@/lib/reviews/schemas";

import { apiQuery, CHUNK_SIZE, PAGE_SIZE, type CatalogFilters } from "./filters";
import {
  categoryListSchema,
  productDetailSchema,
  productPageSchema,
  publicSettingsSchema,
  type ProductCardData,
} from "./schemas";
import { readSettings, UNKNOWN_SETTINGS } from "./settings";

/** A page is not kept waiting longer than this for core-api. */
const TIMEOUT_MS = 5000;

export async function read<T>(path: string, schema: z.ZodType<T>): Promise<T> {
  // The visitor's address, or every visitor shares one rate-limit bucket (B5 1-5).
  const visitor = (await headers()).get("x-forwarded-for");
  return coreApi.request(path, {
    schema,
    headers: visitor ? { "X-Forwarded-For": visitor } : {},
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
}

export const getCategories = cache(
  async () => (await read("/categories", categoryListSchema)).items,
);

export const getShopSettings = cache(async () =>
  readSettings((await read("/settings/public", publicSettingsSchema)).settings),
);

export const getProducts = cache((query: string) =>
  read(`/products?${query}`, productPageSchema),
);

export const getProduct = cache((slug: string) =>
  read(`/products/${encodeURIComponent(slug)}`, productDetailSchema),
);

/** The first page of a product's visible reviews (plan C9 section 5). */
export const getReviews = cache((slug: string) =>
  read(
    `/products/${encodeURIComponent(slug)}/reviews?page=1&page_size=${REVIEWS_PAGE_SIZE}`,
    reviewPageSchema,
  ),
);

/** The first `filters.page` pages of a list, asked for in as few requests as possible. */
export async function getListedProducts(
  filters: CatalogFilters,
): Promise<{ items: ProductCardData[]; total: number }> {
  const wanted = filters.page * PAGE_SIZE;
  const size = Math.min(wanted, CHUNK_SIZE);
  const first = await getProducts(apiQuery(filters, 1, size));
  const requests = Math.ceil(Math.min(wanted, first.total) / size);
  const rest = await Promise.all(
    Array.from({ length: Math.max(requests - 1, 0) }, (_, index) =>
      getProducts(apiQuery(filters, index + 2, size)),
    ),
  );
  // The catalog may change between two requests: no product is listed twice.
  const unique = new Map(
    [first, ...rest].flatMap((page) => page.items).map((item) => [item.id, item]),
  );
  return { items: [...unique.values()].slice(0, wanted), total: first.total };
}

/** For parts a page can do without: a failure is logged and the fallback shown. */
export async function orElse<T>(promise: Promise<T>, fallback: T): Promise<T> {
  try {
    return await promise;
  } catch (error) {
    unstable_rethrow(error); // Next's own signals are not failures
    console.error("Catalog part unavailable", error);
    return fallback;
  }
}

export const getSettingsOrUnknown = () => orElse(getShopSettings(), UNKNOWN_SETTINGS);

/** What the header and the promo bar show. */
export async function getFrameData() {
  const [categories, settings] = await Promise.all([
    orElse(getCategories(), []),
    getSettingsOrUnknown(),
  ]);
  return { categories, settings };
}
