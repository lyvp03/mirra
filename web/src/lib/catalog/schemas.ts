// The catalog answers of core-api (B5 3-2, plan C2 section 3, ADR 0016). They mirror
// `core_api/src/core_api/schemas/catalog.py`.
import { z } from "zod";

const vnd = z.int().nonnegative();

export const categorySchema = z.object({
  slug: z.string(),
  name: z.string(),
  slot: z.enum(["TOP", "BOTTOM", "ONE_PIECE", "OTHER", "ACCESSORY"]),
});

export const categoryListSchema = z.object({ items: z.array(categorySchema) });

const imageSchema = z.object({
  url: z.string(),
  color: z.string().nullable(), // null: shown for every colour
  kind: z.enum(["MODEL", "FLAT_LAY"]),
  position: z.int(),
});

const cardVariantSchema = z.object({
  id: z.string(),
  color: z.string(),
  color_hex: z.string().nullable(),
  size: z.string(),
  in_stock: z.boolean(),
  effective_price: vnd,
});

export const productCardSchema = z.object({
  id: z.string(),
  slug: z.string(),
  name: z.string(),
  name_vi: z.string().nullable(),
  category: z.string(),
  description: z.string(),
  material: z.string().nullable(),
  price: vnd, // before any promotion
  sale_price: vnd.nullable(),
  try_on_enabled: z.boolean(),
  rating_avg: z.number().nullable(),
  rating_count: z.int(),
  sold_count: z.int(), // units on delivered orders
  variants: z.array(cardVariantSchema), // by colour, then size
  images: z.array(imageSchema), // by colour, then position; the first is the thumbnail
});

export const productDetailSchema = productCardSchema.extend({
  variants: z.array(cardVariantSchema.extend({ low_stock: z.int().nullable() })),
  size_chart: z
    .object({ name: z.string(), measurements: z.record(z.string(), z.unknown()) })
    .nullable(),
});

export const productPageSchema = z.object({
  items: z.array(productCardSchema),
  page: z.int(),
  page_size: z.int(),
  total: z.int(),
});

export const publicSettingsSchema = z.object({
  settings: z.record(z.string(), z.unknown()),
});

export type Category = z.infer<typeof categorySchema>;
export type ProductImage = z.infer<typeof imageSchema>;
export type ProductCardData = z.infer<typeof productCardSchema>;
export type ProductDetail = z.infer<typeof productDetailSchema>;
export type ProductPage = z.infer<typeof productPageSchema>;
export type SizeChart = NonNullable<ProductDetail["size_chart"]>;
