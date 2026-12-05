"use client";

// The review routes of core-api (B5 3-2, 3-3; UC11; plan C9 section 2).
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import type { ApiClient } from "@/lib/api/client";
import { ADMIN_KEY, PAGE_SIZE, retry } from "@/lib/admin/api";
import { isStaff } from "@/lib/admin/forms";
import { useAuth, useSession } from "@/lib/auth/context";

import {
  adminReviewPageSchema,
  adminReviewSchema,
  reviewPageSchema,
  reviewSchema,
  REVIEWS_PAGE_SIZE,
  type AdminReview,
  type AdminReviewPage,
  type Review,
  type ReviewBody,
  type ReviewPage,
} from "./schemas";

const TIMEOUT_MS = 15_000;
const signal = () => AbortSignal.timeout(TIMEOUT_MS);

/** A page of a product's visible reviews (Public). */
export function fetchReviews(client: ApiClient, slug: string, page: number): Promise<ReviewPage> {
  return client.request(
    `/products/${encodeURIComponent(slug)}/reviews?page=${page}&page_size=${REVIEWS_PAGE_SIZE}`,
    { schema: reviewPageSchema, signal: signal() },
  );
}

/** UC11.1: the signed-in owner of a DELIVERED order, once per line (D11). */
export function createReview(client: ApiClient, code: string, body: ReviewBody): Promise<Review> {
  return client.request(`/orders/${encodeURIComponent(code)}/reviews`, {
    method: "POST",
    body,
    schema: reviewSchema,
    signal: signal(),
  });
}

export type ReviewFilter = { productId: string; hidden?: boolean; page: number };

export function fetchAdminReviews(client: ApiClient, { productId, hidden, page }: ReviewFilter): Promise<AdminReviewPage> {
  const query = new URLSearchParams({ product_id: productId, page: String(page), page_size: String(PAGE_SIZE) });
  if (hidden !== undefined) query.set("hidden", String(hidden));
  return client.request(`/admin/reviews?${query}`, { schema: adminReviewPageSchema, signal: signal() });
}

/** UC11.2: a hidden review leaves the product page and its average (D15). */
export function setReviewHidden(
  client: ApiClient,
  review: Pick<AdminReview, "order_id" | "variant_id">,
  hidden: boolean,
): Promise<AdminReview> {
  return client.request(
    `/admin/reviews/${encodeURIComponent(review.order_id)}/${encodeURIComponent(review.variant_id)}`,
    { method: "PATCH", body: { hidden }, schema: adminReviewSchema, signal: signal() },
  );
}

export const adminReviewsKey = (filter: ReviewFilter) =>
  [...ADMIN_KEY, "reviews", filter.productId, String(filter.hidden ?? ""), filter.page] as const;

/** The A04 "Đánh giá" tab: Staff and Admin (D14). */
export function useAdminReviews(filter: ReviewFilter) {
  const { coreApi } = useAuth();
  const { user } = useSession();
  return useQuery({
    queryKey: adminReviewsKey(filter),
    queryFn: () => fetchAdminReviews(coreApi, filter),
    enabled: isStaff(user),
    retry,
    placeholderData: keepPreviousData,
  });
}
