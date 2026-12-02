// The cart answers of core-api (B5 3-2, plan C4 section 2, ADR 0021).
import { z } from "zod";

const vnd = z.int().nonnegative();

/** At most this many of one variant in a cart (B7 4-6); `PUT` refuses more. */
export const LINE_MAX = 10;
/** At most this many lines in the browser's cart, and in one merge (plan C4 rule 6). */
export const LINES_MAX = 50;

export const cartLineSchema = z.object({
  variant_id: z.string(),
  product_id: z.string(),
  product_slug: z.string(),
  /** The English trade name, the main name everywhere (ADR 0019). */
  product_name: z.string(),
  color: z.string(),
  size: z.string(),
  quantity: z.int().min(1).max(LINE_MAX),
  /** What one costs now; `null` when the line cannot be bought. */
  unit_price: vnd.nullable(),
  /** The price before a promotion. */
  original_price: vnd.nullable(),
  thumbnail_url: z.string().nullable(),
  /** The stock covers the quantity. */
  in_stock: z.boolean(),
  /** The stock when it is below the quantity ("Chỉ còn n"), else `null`. */
  available: z.int().nonnegative().nullable(),
  /** Published and priced: a line that is not can only be removed. */
  purchasable: z.boolean(),
});

export const cartSchema = z.object({
  items: z.array(cartLineSchema),
  /** Of the purchasable lines. */
  subtotal: vnd,
});

export const mergeSchema = cartSchema.extend({
  skipped: z.array(z.object({ variant_id: z.string(), reason: z.string() })).default([]),
});

export type CartLine = z.infer<typeof cartLineSchema>;
export type Cart = z.infer<typeof cartSchema>;
export type MergeAnswer = z.infer<typeof mergeSchema>;

export const EMPTY_CART: Cart = { items: [], subtotal: 0 };

/** A line that can go to checkout: sold, and the stock covers it. */
export const isSelectable = (line: CartLine) =>
  line.purchasable && line.in_stock && line.unit_price !== null;
