"use client";

// S19 "Đánh giá sản phẩm" (UC11.1; plan C9 section 5, D11): the signed-in owner of a delivered
// order rates one line, 1 to 5 stars, with an optional text of up to 2000 characters. Once per
// line, never edited; core refuses with REVIEW_NOT_ALLOWED or ALREADY_REVIEWED.
import { useMutation } from "@tanstack/react-query";
import { Star } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { ProductPhoto } from "@/components/shop/product-photo";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Modal, ModalClose } from "@/components/ui/modal";
import { ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";
import { photoUrl } from "@/lib/chat/links";
import type { OrderItem } from "@/lib/orders/schemas";
import { createReview } from "@/lib/reviews/api";
import { MAX_RATING, MAX_REVIEW_CHARS, reviewLength, type ReviewBody } from "@/lib/reviews/schemas";
import { cn } from "@/lib/utils";

export function ReviewDialog({
  code,
  item,
  onDone,
}: {
  code: string;
  item: OrderItem;
  /** The order is read again: the line then shows its stars. */
  onDone: () => void;
}) {
  const t = useTranslations("reviews.write");
  const errors = useTranslations("errors");
  const { coreApi } = useAuth();
  const id = useId();
  const [open, setOpen] = useState(false);
  const [rating, setRating] = useState(0);
  const [content, setContent] = useState("");
  const [missing, setMissing] = useState(false);
  const send = useMutation({
    mutationFn: (body: ReviewBody) => createReview(coreApi, code, body),
    onSuccess: () => {
      setOpen(false);
      onDone();
    },
    onError: (error) => {
      // Written meanwhile (another tab): the line shows the review once read again.
      if (error instanceof ApiError && error.code === "ALREADY_REVIEWED") onDone();
    },
  });

  function show(next: boolean) {
    setOpen(next);
    if (!next) return;
    setRating(0);
    setContent("");
    setMissing(false);
    send.reset();
  }

  const length = reviewLength(content);
  const tooLong = length > MAX_REVIEW_CHARS;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (send.isPending) return;
    setMissing(rating === 0);
    if (rating === 0 || tooLong) return;
    const text = content.trim();
    send.mutate({ variant_id: item.variant_id, rating, ...(text ? { content: text } : {}) });
  }

  const refusedCode = send.error instanceof ApiError ? send.error.code : null;
  const refusal = refusedCode && t.has(`errors.${refusedCode}` as never) ? t(`errors.${refusedCode}` as never) : null;
  const photo = item.thumbnail_url ? photoUrl(item.thumbnail_url) : null;
  return (
    <>
      <Button size="sm" variant="outline" aria-label={t("openOf", { name: item.product_name })} onClick={() => show(true)}>
        {t("open")}
      </Button>
      <Modal open={open} onOpenChange={show} title={t("title")}>
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex items-center gap-3">
            <span className="relative block aspect-product w-14 shrink-0 bg-image">
              {photo ? <ProductPhoto src={photo} alt="" /> : null}
            </span>
            <div className="flex min-w-0 flex-col text-small">
              <span className="font-medium wrap-anywhere">{item.product_name}</span>
              <span className="text-caption text-muted">
                {t("line", { color: item.color, size: item.size, code })}
              </span>
            </div>
          </div>

          <fieldset aria-describedby={missing ? `${id}-missing` : `${id}-chosen`} className="flex flex-col gap-2">
            <legend className="mb-2 text-small font-medium">{t("quality")}</legend>
            <div className="flex gap-1">
              {Array.from({ length: MAX_RATING }, (_, index) => {
                const value = index + 1;
                return (
                  <label
                    key={value}
                    className="grid size-11 cursor-pointer place-items-center has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-wine"
                  >
                    <input
                      type="radio"
                      name={`${id}-rating`}
                      value={value}
                      checked={rating === value}
                      onChange={() => {
                        setRating(value);
                        setMissing(false);
                      }}
                      className="sr-only"
                    />
                    <span className="sr-only">{t("star", { count: value })}</span>
                    <Star
                      aria-hidden
                      className={cn("size-7", value <= rating ? "fill-foreground text-foreground" : "text-muted")}
                    />
                  </label>
                );
              })}
            </div>
            {missing ? (
              <p id={`${id}-missing`} className="text-caption text-danger">
                {t("ratingRequired")}
              </p>
            ) : (
              <p id={`${id}-chosen`} aria-live="polite" className="text-caption text-muted">
                {rating ? t("chosen", { rating, max: MAX_RATING }) : t("choose")}
              </p>
            )}
          </fieldset>

          <div className="flex flex-col gap-1.5">
            <div className="flex items-baseline justify-between gap-3">
              <label htmlFor={`${id}-content`} className="text-small font-medium">
                {t("content")}
              </label>
              <span id={`${id}-count`} className={cn("text-caption", tooLong ? "text-danger" : "text-muted")}>
                {t("count", { count: length, max: MAX_REVIEW_CHARS })}
              </span>
            </div>
            <textarea
              id={`${id}-content`}
              value={content}
              rows={5}
              placeholder={t("placeholder")}
              aria-invalid={tooLong || undefined}
              aria-describedby={tooLong ? `${id}-count ${id}-long` : `${id}-count`}
              onChange={(event) => setContent(event.target.value)}
              className="w-full border border-border bg-background px-3 py-2 text-body hover:border-muted aria-invalid:border-danger"
            />
            {tooLong ? (
              <p id={`${id}-long`} className="text-caption text-danger">
                {t("tooLong", { max: MAX_REVIEW_CHARS })}
              </p>
            ) : (
              <p className="text-caption text-muted">{t("optional")}</p>
            )}
          </div>

          {send.error ? <Banner tone="danger">{refusal ?? errorMessage(errors, send.error)}</Banner> : null}
          <div className="flex flex-wrap justify-end gap-3">
            <ModalClose asChild>
              <Button variant="outline">{t("cancel")}</Button>
            </ModalClose>
            <Button type="submit" disabled={send.isPending} aria-busy={send.isPending}>
              {send.isPending ? t("sending") : t("submit")}
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}
