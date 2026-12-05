// Reviews (B5 3-2, 3-3; UC11; plan C9 section 2, D11-D15). They mirror
// `core_api/src/core_api/schemas/reviews.py`.
import { z } from "zod";

export const MIN_RATING = 1;
export const MAX_RATING = 5;
/** `MAX_REVIEW_CHARS` of core, in characters (code points). */
export const MAX_REVIEW_CHARS = 2000;
/** The product page shows this many at a time. */
export const REVIEWS_PAGE_SIZE = 5;

const rating = z.int().min(MIN_RATING).max(MAX_RATING);

/** A visible review on the product page; the author as "Anh N." (D13). */
export const reviewSchema = z.object({
  rating,
  content: z.string().nullable(),
  created_at: z.string(),
  author: z.string(),
  color: z.string(),
  size: z.string(),
});

export const reviewPageSchema = z.object({
  items: z.array(reviewSchema),
  page: z.int(),
  page_size: z.int(),
  total: z.int(),
});

/** `OrderItemOut.review`: the buyer's own review of the line, hidden or not. */
export const lineReviewSchema = z.object({
  rating,
  content: z.string().nullable(),
  hidden: z.boolean(),
  created_at: z.string(),
});

/** One review as the staff moderate it (D14). */
export const adminReviewSchema = z.object({
  order_id: z.string(),
  order_code: z.string(),
  variant_id: z.string(),
  product_id: z.string(),
  product_name: z.string(),
  color: z.string(),
  size: z.string(),
  rating,
  content: z.string().nullable(),
  hidden: z.boolean(),
  created_at: z.string(),
  author: z.object({ id: z.string(), full_name: z.string(), email: z.string() }),
});

export const adminReviewPageSchema = z.object({
  items: z.array(adminReviewSchema),
  page: z.int(),
  page_size: z.int(),
  total: z.int(),
});

export type Review = z.infer<typeof reviewSchema>;
export type ReviewPage = z.infer<typeof reviewPageSchema>;
export type LineReview = z.infer<typeof lineReviewSchema>;
export type AdminReview = z.infer<typeof adminReviewSchema>;
export type AdminReviewPage = z.infer<typeof adminReviewPageSchema>;

/** `POST /orders/{code}/reviews`. */
export type ReviewBody = { variant_id: string; rating: number; content?: string };

/** Characters as core counts them. */
export const reviewLength = (text: string) => [...text].length;
