"use client";

// The reviews of S04 (UC11; plan C9 section 5, D13, D15): the average and count, then the visible
// reviews newest first. The first page comes rendered from the server; "Xem thêm đánh giá" reads
// the next ones in the browser.
import { useMutation } from "@tanstack/react-query";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";
import { fetchReviews } from "@/lib/reviews/api";
import { MAX_RATING, type Review, type ReviewPage } from "@/lib/reviews/schemas";

import { Stars } from "./stars";

/** The anchor the rating by the product's name leads to. */
export const REVIEWS_ANCHOR = "danh-gia";

/** "4,8": one decimal, as core rounds it (D15). */
export function useRating() {
  const format = useFormatter();
  return (value: number) => format.number(value, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

/** The stars, the average and the count by the product's name, leading to the reviews. */
export function RatingSummary({ average, count }: { average: number | null; count: number }) {
  const t = useTranslations("reviews");
  const rating = useRating();
  if (!count || average === null) return null;
  return (
    <a
      href={`#${REVIEWS_ANCHOR}`}
      aria-label={t("summaryLabel", { rating: rating(average), max: MAX_RATING, count })}
      className="flex w-fit items-center gap-2 text-small hover:underline"
    >
      <Stars rating={average} />
      <span aria-hidden className="font-medium">
        {rating(average)}
      </span>
      <span aria-hidden className="text-muted">
        {t("count", { count })}
      </span>
    </a>
  );
}

export function ProductReviews({
  slug,
  average,
  count,
  first,
}: {
  slug: string;
  average: number | null;
  count: number;
  /** Page 1 as the server read it; null when it could not. */
  first: ReviewPage | null;
}) {
  const t = useTranslations("reviews");
  const errors = useTranslations("errors");
  const rating = useRating();
  const { coreApi } = useAuth();
  const [pages, setPages] = useState<ReviewPage[]>(first ? [first] : []);
  const items = pages.flatMap((page) => page.items);
  const last = pages.at(-1);
  const more = useMutation({
    mutationFn: () => fetchReviews(coreApi, slug, (last?.page ?? 0) + 1),
    onSuccess: (page) => setPages((current) => [...current, page]),
  });
  const hasMore = last ? items.length < last.total && last.items.length > 0 : true;

  return (
    <section id={REVIEWS_ANCHOR} aria-labelledby={`${REVIEWS_ANCHOR}-title`} className="flex scroll-mt-20 flex-col gap-4">
      <h2 id={`${REVIEWS_ANCHOR}-title`} className="text-section">
        {t("title")}
      </h2>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-y border-border py-4">
        {count && average !== null ? (
          <>
            <p className="flex items-center gap-3">
              <span className="text-title font-medium">{t("average", { rating: rating(average), max: MAX_RATING })}</span>
              <Stars rating={average} className="[&_svg]:size-5" />
            </p>
            <p className="text-small text-muted">{t("fromBuyers", { count })}</p>
          </>
        ) : (
          <p className="text-small text-muted">{t("none")}</p>
        )}
      </div>

      {items.length ? (
        <ul className="flex flex-col">
          {items.map((review, index) => (
            <li key={`${review.created_at}-${index}`}>
              <ReviewRow review={review} />
            </li>
          ))}
        </ul>
      ) : null}
      {more.error ? <Banner tone="danger">{`${t("loadFailed")} ${errorMessage(errors, more.error)}`}</Banner> : null}
      {!first && !pages.length && !more.error ? <p className="text-small text-muted">{t("unavailable")}</p> : null}
      {count > 0 && (hasMore || pages.length > 1) ? (
        <div className="flex flex-wrap justify-center gap-3">
          {hasMore ? (
            <Button
              variant="outline"
              disabled={more.isPending}
              aria-busy={more.isPending}
              onClick={() => more.mutate()}
            >
              {pages.length ? t("more") : t("load")}
            </Button>
          ) : null}
          {pages.length > 1 ? (
            <Button
              variant="outline"
              onClick={() => {
                // Back to the first page, and to the top of the section so the list does not jump away.
                setPages((current) => current.slice(0, 1));
                document.getElementById(REVIEWS_ANCHOR)?.scrollIntoView({ block: "start" });
              }}
            >
              {t("less")}
            </Button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function ReviewRow({ review }: { review: Review }) {
  const t = useTranslations("reviews");
  const format = useFormatter();
  const day = format.dateTime(new Date(review.created_at), { day: "2-digit", month: "2-digit", year: "numeric" });
  return (
    <article className="flex flex-col gap-1.5 border-b border-border py-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Stars rating={review.rating} />
        <span className="sr-only">{t("stars", { rating: review.rating, max: MAX_RATING })}</span>
        <span className="text-small font-medium">{review.author}</span>
        <span className="text-caption text-muted">
          {t("meta", { size: review.size, color: review.color, date: day })}
        </span>
      </div>
      {review.content ? <p className="text-small whitespace-pre-line wrap-anywhere">{review.content}</p> : null}
    </article>
  );
}
