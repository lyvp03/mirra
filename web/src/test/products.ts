// The product data of the browser tests, checked against the contract, for the component tests.
import { categorySchema } from "@/lib/catalog/schemas";
import {
  adminImageSchema,
  adminProductRowSchema,
  adminProductSchema,
  promotionSchema,
  type AdminProduct,
  type AdminProductRow,
  type Promotion,
} from "@/lib/admin/catalog-schemas";
import { adminFaqSchema, type AdminFaq } from "@/lib/admin/faqs";

import * as data from "./products-data.mjs";

export const MEDIA = "http://media.test";

export {
  DRAFT,
  DRESSES,
  ENDED_PROMOTION,
  FAQ_ID,
  IMAGE_1,
  IMAGE_2,
  PRODUCT_ID,
  PROMOTION_ACTIVE,
  PROMOTION_ENDED,
  SIZE_CHART,
  SIZE_CHARTS,
  VARIANT_M,
  VARIANT_S,
} from "./products-data.mjs";

export const productRow = (change: Partial<AdminProductRow> = {}): AdminProductRow =>
  adminProductRowSchema.parse(data.adminProductRow(MEDIA, change));

export const newProduct = (change: Partial<AdminProduct> = {}): AdminProduct =>
  adminProductSchema.parse(data.adminProduct(MEDIA, change));

export const stockedProduct = (change: Partial<AdminProduct> = {}): AdminProduct =>
  adminProductSchema.parse(data.stockedProduct(MEDIA, change));

export const BAGS = categorySchema.parse(data.BAGS);

export const adminImage = (change: Partial<AdminProduct["images"][number]> = {}): AdminProduct["images"][number] =>
  adminImageSchema.parse(data.adminImage(MEDIA, change));
export const adminVariant = data.adminVariant;

export const promotion = (change: Partial<Promotion> = {}): Promotion => promotionSchema.parse(data.promotion(change));

export const adminFaq = (change: Partial<AdminFaq> = {}): AdminFaq => adminFaqSchema.parse(data.adminFaq(change));
