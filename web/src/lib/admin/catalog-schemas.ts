// The product, photo, price and promotion answers of core-api for the staff (B5 3-3, 3-4) in the
// shapes of plan C8 section 2 (docs/plans/c8-products-prices.md, ADR 0028), and the product draft
// of ai-service (B5 4-1).
import { z } from "zod";

import { categorySchema } from "@/lib/catalog/schemas";

const vnd = z.int().nonnegative();

/** A page of B5 1-3. */
const pageOf = <T extends z.ZodType>(item: T) =>
  z.object({ items: z.array(item), page: z.int(), page_size: z.int(), total: z.int() });

export const PRODUCT_STATUSES = ["HIDDEN", "PUBLISHED"] as const;
export const productStatusSchema = z.enum(PRODUCT_STATUSES);
export type ProductStatus = z.infer<typeof productStatusSchema>;

export const IMAGE_KINDS = ["MODEL", "FLAT_LAY"] as const;
export const imageKindSchema = z.enum(IMAGE_KINDS);
export type ImageKind = z.infer<typeof imageKindSchema>;

/** What a product still lacks before it may be published (D3). */
export const MISSING = ["PRICE", "VARIANT", "IMAGE"] as const;
export const missingSchema = z.enum(MISSING);
export type Missing = z.infer<typeof missingSchema>;

/** `AdminProductRow`: one line of A03. */
export const adminProductRowSchema = z.object({
  id: z.string(),
  slug: z.string(),
  name: z.string(),
  name_vi: z.string().nullable(),
  category: categorySchema,
  status: productStatusSchema,
  price: vnd.nullable(),
  sale_price: vnd.nullable(),
  try_on_enabled: z.boolean(),
  ai_generated: z.boolean(),
  variant_count: z.int().nonnegative(),
  stock_total: z.int().nonnegative(),
  thumbnail_url: z.string().nullable(),
  updated_at: z.string(),
});

export const adminProductPageSchema = pageOf(adminProductRowSchema);

export const adminVariantSchema = z.object({
  id: z.string(),
  sku: z.string(),
  color: z.string(),
  color_hex: z.string().nullable(),
  size: z.string(),
  weight_gram: z.int().positive(),
  stock: z.int().nonnegative(),
  /** Order lines or ledger rows: the colour and size are fixed and it cannot be deleted. */
  has_history: z.boolean(),
});

export const adminImageSchema = z.object({
  id: z.string(),
  url: z.string(),
  /** `null`: shown for every colour. */
  color: z.string().nullable(),
  kind: imageKindSchema,
  position: z.int().nonnegative(),
  /** The photo try-on uses for its colour (ADR 0003 §5), decided by core. */
  is_tryon_reference: z.boolean(),
});

export const adminColourSchema = z.object({
  color: z.string(),
  color_hex: z.string().nullable(),
  has_reference: z.boolean(),
});

/** `AdminProduct`: the editor A04. */
export const adminProductSchema = adminProductRowSchema.extend({
  description: z.string(),
  material: z.string().nullable(),
  size_chart: z.object({ id: z.string(), name: z.string() }).nullable(),
  variants: z.array(adminVariantSchema),
  images: z.array(adminImageSchema),
  colours: z.array(adminColourSchema),
  publish_missing: z.array(missingSchema),
  can_delete: z.boolean(),
});

/** `PATCH /admin/images/{id}`: the photos of that colour, renumbered. */
export const imageListSchema = z.object({ items: z.array(adminImageSchema) });

export const PROMOTION_STATES = ["SCHEDULED", "ACTIVE", "ENDED"] as const;
export const promotionStateSchema = z.enum(PROMOTION_STATES);
export type PromotionState = z.infer<typeof promotionStateSchema>;

export const promotionSchema = z.object({
  id: z.string(),
  product_id: z.string(),
  sale_price: vnd,
  starts_at: z.string(),
  ends_at: z.string(),
  state: promotionStateSchema,
});

export const promotionListSchema = z.object({ items: z.array(promotionSchema) });

export const sizeChartListSchema = z.object({
  items: z.array(z.object({ id: z.string(), name: z.string() })),
});

/** The answer of `POST /ai/v1/product-drafts`: it prefills the form, nothing is saved. */
export const productDraftSchema = z.object({
  name: z.string(),
  name_vi: z.string().nullish(),
  description: z.string(),
  material: z.string().nullish(),
  suggested_category: z.object({ slug: z.string(), name: z.string() }).nullish(),
  colors: z.array(z.string()),
  tags: z.array(z.string()),
  ai_generated: z.boolean().default(true),
});

export type AdminProductRow = z.infer<typeof adminProductRowSchema>;
export type AdminProductPage = z.infer<typeof adminProductPageSchema>;
export type AdminVariant = z.infer<typeof adminVariantSchema>;
export type AdminImage = z.infer<typeof adminImageSchema>;
export type AdminColour = z.infer<typeof adminColourSchema>;
export type AdminProduct = z.infer<typeof adminProductSchema>;
export type Promotion = z.infer<typeof promotionSchema>;
export type SizeChart = z.infer<typeof sizeChartListSchema>["items"][number];
export type ProductDraft = z.infer<typeof productDraftSchema>;

/** `POST /admin/products`. */
export type ProductBody = {
  name: string;
  name_vi?: string | null;
  slug?: string;
  category: string;
  size_chart_id?: string | null;
  description: string;
  material?: string | null;
  ai_generated?: boolean;
};

/** `PATCH /admin/products/{id}`: only the members sent change. */
export type ProductPatch = Partial<Omit<ProductBody, "ai_generated">> & { status?: ProductStatus };

/** `POST /admin/products/{id}/variants`. */
export type VariantBody = {
  color: string;
  color_hex?: string;
  size: string;
  sku?: string;
  weight_gram?: number;
  stock: number;
};

/** `PATCH /admin/variants/{id}`; `color` and `size` only without history. */
export type VariantPatch = Partial<Pick<VariantBody, "color" | "color_hex" | "size" | "sku" | "weight_gram">>;

/** `POST /admin/products/{id}/images` (multipart). */
export type ImageUpload = { file: Blob; kind: ImageKind; color: string | null; position?: number };

/** `PATCH /admin/images/{id}`. */
export type ImagePatch = { position?: number; color?: string | null; kind?: ImageKind };

/** `POST /admin/products/{id}/promotions` and `PATCH /admin/promotions/{id}`. */
export type PromotionBody = { sale_price: number; starts_at: string; ends_at: string };
