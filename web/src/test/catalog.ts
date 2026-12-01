// The catalog of the browser tests, checked against the contract, for component tests.
import {
  categoryListSchema,
  productDetailSchema,
  type ProductDetail,
} from "@/lib/catalog/schemas";

import { buildCatalog, CATEGORIES as RAW_CATEGORIES } from "./catalog-data.mjs";

export const CATEGORIES = categoryListSchema.parse({ items: RAW_CATEGORIES }).items;

export const PRODUCTS: ProductDetail[] = buildCatalog("http://media.test").map((product) =>
  productDetailSchema.parse(product),
);

export function productBySlug(slug: string): ProductDetail {
  const found = PRODUCTS.find((product) => product.slug === slug);
  if (!found) throw new Error(`No such product in the test catalog: ${slug}`);
  return found;
}
