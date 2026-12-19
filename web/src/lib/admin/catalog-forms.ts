/**
 * What the product editor A04 checks before sending (plan C8 sections 2 and
 * 4, ADR 0028); core-api stays the judge. Messages are keys of `admin.products.validation`.
 */
import { z } from "zod";

import type en from "../../../messages/en.json";

import type { PixelSize } from "./image-file";
import type { AdminImage, AdminProduct } from "./catalog-schemas";

export type ProductValidationKey = keyof typeof en.admin.products.validation;

const message = (key: ProductValidationKey) => key;
// core-api counts characters (code points), not the UTF-16 units of `String.length`.
const characters = (value: string) => [...value].length;

export const NAME_MAX = 200;
export const SLUG_MAX = 220;
export const DESCRIPTION_MAX = 5000;
export const MATERIAL_MAX = 200;
export const COLOR_MAX = 50;
export const SIZE_MAX = 10;
export const PRICE_MAX = 100_000_000;
export const DRAFT_NOTE_MAX = 1000; // ai-service `MAX_NOTE_CHARS`
export const DRAFT_PHOTOS_MAX = 4; // B5 4-1
export const IMAGES_PER_COLOUR_MAX = 10; // D9
export const IMAGE_BYTES_MAX = 5 * 1024 * 1024; // B1 6-2
export const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"] as const;
export const IMAGE_MIN: PixelSize = { width: 480, height: 600 }; // D9
/** 4:5, give or take 1 % (D9; B8 ui-standardization: 720×900, never cropped). */
export const IMAGE_RATIO = 4 / 5;
export const IMAGE_RATIO_TOLERANCE = 0.01;

/** The sizes the variant helper offers; others can be typed. */
export const COMMON_SIZES = ["XS", "S", "M", "L", "XL", "XXL", "FREESIZE"] as const;

/**
 * The parcel weight a new variant starts with, by category (ADR 0003 item 10; D10). Core falls
 * back to its own default when none is sent.
 */
export const DEFAULT_WEIGHT_GRAM: Record<string, number> = {
  "ao-so-mi-ao-kieu": 200,
  "ao-thun-croptop": 180,
  "ao-len-cardigan": 350,
  quan: 400,
  "chan-vay": 300,
  "dam-vay-lien": 350,
  jumpsuit: 450,
  "ao-khoac": 600,
  "giay-dep": 700,
  "tui-xach": 500,
};

export function defaultWeight(categorySlug: string | undefined): number | undefined {
  return categorySlug ? DEFAULT_WEIGHT_GRAM[categorySlug] : undefined;
}

const required = (max: number, empty: ProductValidationKey, tooLong: ProductValidationKey) =>
  z
    .string()
    .trim()
    .min(1, message(empty))
    .refine((value) => characters(value) <= max, message(tooLong));

const optional = (max: number, tooLong: ProductValidationKey) =>
  z
    .string()
    .trim()
    .refine((value) => characters(value) <= max, message(tooLong));

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
export const SKU = /^[A-Z0-9-]{3,50}$/;
export const HEX = /^#[0-9a-f]{6}$/i;

/** The "Thông tin" section: `POST /admin/products` and `PATCH` of the same fields. */
export const productInfoSchema = z.object({
  name: required(NAME_MAX, "nameRequired", "nameTooLong"),
  name_vi: optional(NAME_MAX, "nameViTooLong"),
  slug: optional(SLUG_MAX, "slugInvalid").refine((value) => value === "" || SLUG.test(value), message("slugInvalid")),
  category: z.string().min(1, message("categoryRequired")),
  size_chart_id: z.string(),
  material: optional(MATERIAL_MAX, "materialTooLong"),
  description: required(DESCRIPTION_MAX, "descriptionRequired", "descriptionTooLong"),
});
export type ProductInfoInput = z.input<typeof productInfoSchema>;
export type ProductInfo = z.output<typeof productInfoSchema>;

/** A whole number of đồng, its thousands apart or not: 649000, 649.000, 649 000. Never 12.5. */
const money = (invalid: ProductValidationKey) =>
  z
    .string()
    .trim()
    .refine((value) => /^(?:\d{1,9}|\d{1,3}(?:[.,\s]\d{3}){1,2})$/.test(value), message(invalid))
    .transform((value) => Number(value.replace(/\D/g, "")));

/** `PUT /admin/products/{id}/price` (Admin). */
export const priceSchema = z.object({
  price: money("priceInvalid").refine((value) => value >= 1 && value <= PRICE_MAX, message("priceInvalid")),
});

/** The "Biến thể" helper: one colour with several sizes, each a `POST .../variants`. */
export function variantSchema() {
  return z
    .object({
      color: required(COLOR_MAX, "colorRequired", "colorTooLong"),
      color_hex: z.string().regex(HEX, message("hexInvalid")),
      sizes: z
        .array(z.string().trim().min(1).max(SIZE_MAX))
        .min(1, message("sizesRequired"))
        .refine((sizes) => new Set(sizes.map((size) => size.toUpperCase())).size === sizes.length, message("sizesRequired")),
      sku: z
        .string()
        .trim()
        .transform((value) => value.toUpperCase())
        .refine((value) => value === "" || SKU.test(value), message("skuInvalid")),
      weight_gram: z
        .string()
        .trim()
        .refine((value) => value === "" || (/^\d{1,6}$/.test(value) && Number(value) > 0), message("weightInvalid")),
      stock: z
        .string()
        .trim()
        .refine((value) => /^\d{1,6}$/.test(value), message("stockInvalid"))
        .transform(Number),
    })
    .refine((v) => v.sku === "" || v.sizes.length <= 1, {
      path: ["sku"],
      error: message("skuOneSize"),
      when: () => true,
    });
}

/** `PATCH /admin/variants/{id}`. */
export const variantEditSchema = z.object({
  color: required(COLOR_MAX, "colorRequired", "colorTooLong"),
  size: required(SIZE_MAX, "sizesRequired", "sizesRequired"),
  color_hex: z.string().regex(HEX, message("hexInvalid")),
  sku: z
    .string()
    .trim()
    .transform((value) => value.toUpperCase())
    .refine((value) => SKU.test(value), message("skuInvalid")),
  weight_gram: z
    .string()
    .trim()
    .refine((value) => /^\d{1,6}$/.test(value) && Number(value) > 0, message("weightInvalid"))
    .transform(Number),
});

/** A promotion: a fixed sale price under the price, from start to end (D15). */
export function promotionFormSchema(price: number) {
  return z
    .object({
      sale_price: money("salePriceInvalid")
        .refine((value) => value > 0, message("salePriceInvalid"))
        .refine((value) => value < price, message("salePriceNotLower")),
      starts_at: z.string().min(1, message("startRequired")),
      ends_at: z.string().min(1, message("endRequired")),
    })
    .refine((v) => !v.starts_at || !v.ends_at || v.starts_at < v.ends_at, {
      path: ["ends_at"],
      error: message("endBeforeStart"),
      when: () => true,
    });
}

// Vietnam keeps UTC+7 all year: a `datetime-local` value there is turned into UTC by hand, so
// the browser's own time zone does not matter (D15).
const VIETNAM_OFFSET_MS = 7 * 60 * 60 * 1000;

/** `2026-12-10T09:00` in Vietnam → `2026-12-10T02:00:00.000Z`. */
export function vietnamInputToUtc(local: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(local);
  if (!match) throw new RangeError(`Not a datetime-local value: ${local}`);
  const [year, month, day, hour, minute] = match.slice(1).map(Number);
  return new Date(Date.UTC(year, month - 1, day, hour, minute) - VIETNAM_OFFSET_MS).toISOString();
}

/** The reverse, for the inputs of an edited promotion. */
export function utcToVietnamInput(iso: string): string {
  return new Date(new Date(iso).getTime() + VIETNAM_OFFSET_MS).toISOString().slice(0, 16);
}

export type ImageProblem = "type" | "size" | "ratio" | "small" | "unreadable";

/**
 * The checks core makes again (D9): JPEG, PNG or WebP, at most 5 MB, 4:5 within 1 %, at least
 * 480×600. `pixels` is `null` when the browser could not decode the file.
 */
export function imageProblems(file: { type: string; size: number }, pixels: PixelSize | null): ImageProblem[] {
  const problems: ImageProblem[] = [];
  if (!(IMAGE_TYPES as readonly string[]).includes(file.type)) problems.push("type");
  if (file.size > IMAGE_BYTES_MAX) problems.push("size");
  if (problems.includes("type")) return problems;
  if (pixels === null) return [...problems, "unreadable"];
  if (Math.abs(pixels.width / pixels.height - IMAGE_RATIO) > IMAGE_RATIO * IMAGE_RATIO_TOLERANCE) {
    problems.push("ratio");
  }
  if (pixels.width < IMAGE_MIN.width || pixels.height < IMAGE_MIN.height) problems.push("small");
  return problems;
}

/** The checks of a draft photo, which ai-service makes: type and size only. */
export function draftPhotoProblems(file: { type: string; size: number }): ImageProblem[] {
  return imageProblems(file, { width: 4, height: 5 }).filter((problem) => problem === "type" || problem === "size");
}

/** One group of the "Ảnh" section: the photos of a colour, or (`color: null`) of every colour. */
export type ImageGroup = {
  color: string | null;
  hex: string | null;
  /** A variant colour without a try-on reference (`null` for the "every colour" group). */
  missingReference: boolean;
  images: AdminImage[];
};

/** The variant colours in their order, then colours only photos name, then "every colour". */
export function imageGroups(product: Pick<AdminProduct, "colours" | "images">): ImageGroup[] {
  const byPosition = (a: AdminImage, b: AdminImage) => a.position - b.position;
  const groups: ImageGroup[] = product.colours.map((colour) => ({
    color: colour.color,
    hex: colour.color_hex,
    missingReference: !colour.has_reference,
    images: product.images.filter((image) => image.color === colour.color).sort(byPosition),
  }));
  const known = new Set(product.colours.map((colour) => colour.color));
  for (const image of product.images) {
    if (image.color !== null && !known.has(image.color)) {
      known.add(image.color);
      groups.push({
        color: image.color,
        hex: null,
        missingReference: false,
        images: product.images.filter((other) => other.color === image.color).sort(byPosition),
      });
    }
  }
  groups.push({
    color: null,
    hex: null,
    missingReference: false,
    images: product.images.filter((image) => image.color === null).sort(byPosition),
  });
  return groups;
}

/** The slug is part of the shop's address: it is fixed once the product has been published (D8). */
export const slugLocked = (product: Pick<AdminProduct, "status"> | undefined) => product?.status === "PUBLISHED";

// The AI draft's colours outlive the creation (a new page): they are offered in "Biến thể".
const draftColours = new Map<string, string[]>();

export function rememberDraftColours(productId: string, colours: string[]): void {
  if (colours.length) draftColours.set(productId, colours);
}

export function suggestedColours(productId: string): string[] {
  return draftColours.get(productId) ?? [];
}
