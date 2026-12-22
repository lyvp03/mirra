"use client";

// S23 "Thử đồ của tôi" (UC14, UC30; plan C10 rule 18): the saved photos (three at most, each
// deleted with a confirmation) and the history of results, 20 a page, newest first, each with
// the days it has left. A single result cannot be deleted (ADR 0029 D10): deleting the photo
// takes its results along.
import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { SizeChoice } from "@/components/cart/size-choice";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/context";
import { productPageSchema, type ProductCardData } from "@/lib/catalog/schemas";
import { DEFAULT_TRYON_SETTINGS } from "@/lib/catalog/settings";
import { useTryOnApi } from "@/lib/tryon/api";
import { useTryOn } from "@/lib/tryon/context";
import { tryOnKey, usePhotos, useQuota } from "@/lib/tryon/queries";
import type { TryOnJob, TryOnPhoto } from "@/lib/tryon/schemas";

import { PhotoDeleteDialog } from "./photo-delete";
import { DownloadVideo, ResultVideo, useFreshResult } from "./tryon-result";

const DAY_MS = 24 * 60 * 60_000;
/** `GET /products?ids=` takes 30 ids (B5 3-2). */
const MAX_IDS = 30;

/** Whole days until a result made at `created` is purged (UC30), never below 0. */
export function daysLeft(created: string, retentionDays: number, now = Date.now()): number {
  const end = Date.parse(created) + retentionDays * DAY_MS;
  return Math.max(0, Math.ceil((end - now) / DAY_MS));
}

export function historyHref(page: number): string {
  return page > 1 ? `/account/try-on?page=${page}` : "/account/try-on";
}

export function MyTryOn({ page }: { page: number }) {
  const t = useTranslations("tryon.history");
  const box = useTranslations("tryon.box");
  const errors = useTranslations("errors");
  const { user } = useSession();
  const settings = useTryOn()?.settings ?? DEFAULT_TRYON_SETTINGS;
  const customer = user?.role === "CUSTOMER";
  const quota = useQuota(customer);
  const photos = usePhotos(customer);
  const api = useTryOnApi();
  const history = useQuery({
    queryKey: tryOnKey(user?.id, "history", page),
    queryFn: () => api.history(page),
    enabled: customer,
    retry: false,
  });
  const [deleting, setDeleting] = useState<TryOnPhoto | null>(null);

  if (!customer) return <Banner tone="info">{errors("FORBIDDEN")}</Banner>;

  const pages = history.data ? Math.max(1, Math.ceil(history.data.total / history.data.page_size)) : 1;

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <h1 className="text-title-mobile md:text-title">{t("title")}</h1>
        {quota.data ? (
          <p className="text-small">
            {box(quota.data.video_available ? "quota" : "quotaImages", {
              image: quota.data.image_remaining,
              imageLimit: settings.dailyImageQuota,
              video: quota.data.video_remaining,
              videoLimit: settings.dailyVideoQuota,
            })}
          </p>
        ) : null}
        <p className="text-small text-muted">{t("retention", { days: settings.retentionDays })}</p>
      </header>

      <section aria-labelledby="my-photos" className="flex flex-col gap-3">
        <h2 id="my-photos" className="text-subtitle">
          {t("photos")}
        </h2>
        {photos.error ? <Banner tone="danger">{errorMessage(errors, photos.error)}</Banner> : null}
        {photos.data && !photos.data.length ? (
          <p className="text-small text-muted">{t("noPhotos")}</p>
        ) : null}
        {photos.data?.length ? (
          <ul className="flex flex-wrap gap-3">
            {photos.data.map((photo, index) => (
              <li key={photo.id} className="flex w-28 flex-col gap-1">
                <div className="relative aspect-product bg-image">
                  <Image
                    src={photo.url}
                    alt={t("photoAlt", { n: index + 1 })}
                    fill
                    unoptimized
                    className="object-cover"
                  />
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  aria-label={t("deletePhoto", { n: index + 1 })}
                  onClick={() => setDeleting(photo)}
                >
                  <Trash2 aria-hidden className="size-4" />
                  {t("delete")}
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <section aria-labelledby="my-results" className="flex flex-col gap-3">
        <h2 id="my-results" className="text-subtitle">
          {t("results")}
        </h2>
        {history.isPending ? (
          <p role="status" className="text-small text-muted">
            {box("loading")}
          </p>
        ) : null}
        {history.error ? (
          <div className="flex flex-col items-start gap-2">
            <Banner tone="danger">{errorMessage(errors, history.error)}</Banner>
            <Button variant="outline" size="sm" onClick={() => void history.refetch()}>
              {box("retry")}
            </Button>
          </div>
        ) : null}
        {history.data && !history.data.items.length ? (
          <p className="text-small text-muted">{t("empty")}</p>
        ) : null}
        {history.data?.items.length ? (
          <ResultGrid jobs={history.data.items} retentionDays={settings.retentionDays} />
        ) : null}
        {history.data && pages > 1 ? (
          <nav aria-label={t("pagination")} className="flex items-center justify-between gap-3 text-small">
            {page > 1 ? (
              <Link href={historyHref(page - 1)} className="underline underline-offset-4">
                {t("previous")}
              </Link>
            ) : (
              <span />
            )}
            <span>{t("page", { page, total: pages })}</span>
            {page < pages ? (
              <Link href={historyHref(page + 1)} className="underline underline-offset-4">
                {t("next")}
              </Link>
            ) : (
              <span />
            )}
          </nav>
        ) : null}
      </section>

      {deleting ? <PhotoDeleteDialog photo={deleting} onClose={() => setDeleting(null)} /> : null}
    </div>
  );
}

/** The products of the page's results, for their addresses and the cart. */
function useProductsOf(jobs: TryOnJob[]) {
  const { coreApi } = useAuth();
  const ids = [
    ...new Set(jobs.flatMap((job) => job.items.map((item) => item.product_id ?? "")).filter(Boolean)),
  ].slice(0, MAX_IDS);
  const query = useQuery({
    queryKey: ["products-by-id", ids],
    queryFn: () =>
      coreApi.request(`/products?ids=${ids.join(",")}&page_size=${MAX_IDS}`, {
        schema: productPageSchema,
      }),
    enabled: ids.length > 0,
    staleTime: 60_000,
  });
  const byId = new Map<string, ProductCardData>(
    (query.data?.items ?? []).map((product) => [product.id, product]),
  );
  return byId;
}

function ResultGrid({ jobs, retentionDays }: { jobs: TryOnJob[]; retentionDays: number }) {
  const products = useProductsOf(jobs);
  return (
    <ul className="grid grid-cols-2 gap-4 md:grid-cols-3 page-xl:grid-cols-4">
      {jobs.map((job) => (
        <li key={job.id}>
          <ResultCard job={job} products={products} retentionDays={retentionDays} />
        </li>
      ))}
    </ul>
  );
}

function ResultCard({
  job,
  products,
  retentionDays,
}: {
  job: TryOnJob;
  products: Map<string, ProductCardData>;
  retentionDays: number;
}) {
  const t = useTranslations("tryon.history");
  const format = useFormatter();
  const picture = useFreshResult(job);
  const [adding, setAdding] = useState(false);
  const name = job.items.map((item) => t("item", { name: item.product_name, color: item.color })).join(" + ");
  const known = job.items.map((item) => (item.product_id ? products.get(item.product_id) : undefined));
  const first = known[0];
  const cartable = known.length > 0 && known.every(Boolean);
  return (
    <article className="flex flex-col gap-2 text-small">
      {job.kind === "VIDEO" ? (
        <ResultVideo job={job} name={name} download={false} />
      ) : (
        <div className="relative aspect-product bg-image">
          {picture.url ? (
            <Image
              src={picture.url}
              alt={t("resultAlt", { name })}
              fill
              unoptimized
              className="object-contain"
              onError={picture.onError}
            />
          ) : null}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-1">
        <Badge tone="ai">{t(`kind.${job.kind}`)}</Badge>
      </div>
      <p className="wrap-anywhere">{name}</p>
      <p className="text-caption text-muted">
        {t("dated", {
          date: format.dateTime(new Date(job.completed_at ?? job.created_at), { dateStyle: "short" }),
          days: daysLeft(job.completed_at ?? job.created_at, retentionDays),
        })}
      </p>
      {adding && cartable ? (
        <SizeChoice
          items={job.items.map((item, index) => ({
            variant_id: item.variant_id,
            product_slug: known[index]!.slug,
            name: item.product_name,
            color: item.color,
          }))}
          onCancel={() => setAdding(false)}
        />
      ) : (
        <div className="flex flex-col gap-2">
          {cartable ? (
            <Button size="sm" onClick={() => setAdding(true)}>
              {t("addToCart")}
            </Button>
          ) : null}
          {first ? (
            <Button asChild variant="outline" size="sm">
              <Link href={`/products/${encodeURIComponent(first.slug)}`}>{t("view")}</Link>
            </Button>
          ) : null}
          {/* Last, under the buttons that buy: a result is first something to look at and to buy. */}
          {job.kind === "VIDEO" && picture.url ? <DownloadVideo url={picture.url} /> : null}
        </div>
      )}
    </article>
  );
}
