"use client";

// The "Đánh giá" section of A04 (UC11.2; plan C9 D14): Staff and Admin read every review of the
// product, hidden ones too, and hide or show each. A hidden review leaves the product page and
// its average (D15); its author still sees it on her order.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { Pill } from "@/components/orders/status-badge";
import { Stars } from "@/components/reviews/stars";
import { Button } from "@/components/ui/button";
import { ADMIN_KEY, PAGE_SIZE } from "@/lib/admin/api";
import type { AdminProduct } from "@/lib/admin/catalog-schemas";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";
import { setReviewHidden, useAdminReviews } from "@/lib/reviews/api";
import { MAX_RATING, type AdminReview } from "@/lib/reviews/schemas";
import { cn } from "@/lib/utils";

import { EditorSection } from "./fields";
import { adminOrderHref } from "./orders-table";
import { DataTable, ListState, Td, Th } from "./table";

const FILTERS = ["all", "visible", "hidden"] as const;
type Filter = (typeof FILTERS)[number];
const HIDDEN: Record<Filter, boolean | undefined> = { all: undefined, visible: false, hidden: true };

export function ReviewsSection({ product }: { product: AdminProduct }) {
  const t = useTranslations("admin.reviews");
  const [filter, setFilter] = useState<Filter>("all");
  const [page, setPage] = useState(1);
  const list = useAdminReviews({ productId: product.id, hidden: HIDDEN[filter], page });
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / PAGE_SIZE)) : 1;
  return (
    <EditorSection id="reviews" title={t("title")} text={t("text")}>
      <div role="group" aria-label={t("filter")} className="flex flex-wrap gap-1 border-b border-border">
        {FILTERS.map((value) => (
          <button
            key={value}
            type="button"
            aria-pressed={filter === value}
            onClick={() => {
              setFilter(value);
              setPage(1);
            }}
            className={cn(
              "min-h-9 border-b-2 px-3 text-small",
              filter === value ? "border-foreground font-semibold" : "border-transparent text-muted hover:text-foreground",
            )}
          >
            {t(`filters.${value}`)}
          </button>
        ))}
      </div>
      <ListState
        pending={list.isPending}
        error={list.error}
        empty={list.data && !list.data.items.length ? t(filter === "all" ? "empty" : "emptyFiltered") : null}
        onRetry={() => void list.refetch()}
      />
      {list.data?.items.length ? (
        <>
          <DataTable label={t("table")} busy={list.isFetching}>
            <thead>
              <tr>
                <Th>{t("columns.rating")}</Th>
                <Th>{t("columns.content")}</Th>
                <Th>{t("columns.author")}</Th>
                <Th>{t("columns.order")}</Th>
                <Th>{t("columns.state")}</Th>
                <Th>
                  <span className="sr-only">{t("columns.action")}</span>
                </Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((review) => (
                <ReviewRow key={`${review.order_id}-${review.variant_id}`} review={review} />
              ))}
            </tbody>
          </DataTable>
          {pages > 1 ? (
            <div className="flex items-center justify-end gap-3 text-small">
              <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                {t("previous")}
              </Button>
              <span>{t("page", { page, total: pages })}</span>
              <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                {t("next")}
              </Button>
            </div>
          ) : null}
        </>
      ) : null}
    </EditorSection>
  );
}

function ReviewRow({ review }: { review: AdminReview }) {
  const t = useTranslations("admin.reviews");
  const errors = useTranslations("errors");
  const date = useOrderDate();
  const { coreApi } = useAuth();
  const client = useQueryClient();
  const toggle = useMutation({
    mutationFn: () => setReviewHidden(coreApi, review, !review.hidden),
    onSuccess: () => void client.invalidateQueries({ queryKey: [...ADMIN_KEY, "reviews"] }),
  });
  return (
    <tr>
      <Td className="whitespace-nowrap">
        <Stars rating={review.rating} />
        <span className="sr-only">{t("stars", { rating: review.rating, max: MAX_RATING })}</span>
      </Td>
      <Td>
        {review.content ? (
          <p className="max-w-96 whitespace-pre-line wrap-anywhere">{review.content}</p>
        ) : (
          <span className="text-muted">{t("noText")}</span>
        )}
        <span className="text-caption text-muted">{t("variant", { color: review.color, size: review.size })}</span>
      </Td>
      <Td>
        <span className="block">{review.author.full_name}</span>
        <span className="block text-caption text-muted wrap-anywhere">{review.author.email}</span>
      </Td>
      <Td className="whitespace-nowrap">
        <Link href={adminOrderHref(review.order_id)} className="underline underline-offset-4">
          {review.order_code}
        </Link>
        <span className="block text-caption text-muted">{date(review.created_at)}</span>
      </Td>
      <Td>
        <Pill tone={review.hidden ? "neutral" : "success"}>{t(review.hidden ? "hidden" : "visible")}</Pill>
      </Td>
      <Td className="text-right">
        <Button
          size="sm"
          variant="outline"
          disabled={toggle.isPending}
          aria-busy={toggle.isPending}
          aria-label={t(review.hidden ? "showOf" : "hideOf", { name: review.author.full_name })}
          onClick={() => toggle.mutate()}
        >
          {t(review.hidden ? "show" : "hide")}
        </Button>
        {toggle.error ? (
          <p role="alert" className="mt-1 text-caption text-danger">
            {errorMessage(errors, toggle.error)}
          </p>
        ) : null}
      </Td>
    </tr>
  );
}
