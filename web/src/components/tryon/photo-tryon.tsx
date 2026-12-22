"use client";

// S21 (UC12, UC13, UC32; plan C10 rules 2, 5–10): choose a photo, run the try-on, follow it
// over SSE, then the result with its actions and the video on the same stream.
import { useQueryClient } from "@tanstack/react-query";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { newKey, useTryOnApi, type CreateJobBody } from "@/lib/tryon/api";
import { useTryOn, type TryOnItem } from "@/lib/tryon/context";
import {
  canonicalVariant,
  tryOnKey,
  useGarments,
  useQuota,
  useWebcamAvailability,
  type Garment,
} from "@/lib/tryon/queries";
import { cn } from "@/lib/utils";

import { PhotoPicker } from "./photo-picker";
import { TryOnResult } from "./tryon-result";
import { useRefusal } from "./refusal";
import { IDLE, useJobFollower, type Run } from "./use-job";

export function PhotoTryOn({ items, onWebcam }: { items: TryOnItem[]; onWebcam: () => void }) {
  const t = useTranslations("tryon");
  const errors = useTranslations("errors");
  const format = useFormatter();
  const api = useTryOnApi();
  const tryOn = useTryOn();
  const settings = tryOn?.settings;
  const refusal = useRefusal();
  const follow = useJobFollower();
  const client = useQueryClient();
  const { user } = useSession();
  const { pending, error, garments, refetch } = useGarments(items);
  const quota = useQuota();
  const webcam = useWebcamAvailability(settings?.webcamEnabled !== false);
  const [colors, setColors] = useState<Record<number, string>>({});
  const [photo, setPhoto] = useState<string | null>(null);
  const [run, setRun] = useState<Run>(IDLE);
  const [problem, setProblem] = useState<unknown>(null);

  if (pending) {
    return (
      <p role="status" className="py-8 text-center text-small text-muted">
        {t("box.loading")}
      </p>
    );
  }
  if (error) {
    return (
      <div className="flex flex-col items-start gap-3">
        <Banner tone="danger">{errorMessage(errors, error)}</Banner>
        <Button variant="outline" size="sm" onClick={refetch}>
          {t("box.retry")}
        </Button>
      </div>
    );
  }

  const colorOf = (index: number) => colors[index] ?? garments[index].initial;
  const variants = garments.map((garment, index) => {
    const color = colorOf(index);
    return color ? canonicalVariant(garment.product, color) : null;
  });
  const untriable = variants.some((variant) => variant === null);
  const left = quota.data?.image_remaining;
  const noQuota = left !== undefined && left <= 0;
  const busy = run.phase === "starting" || run.phase === "running";
  const step = run.phase === "idle" || run.phase === "starting" ? 0 : run.phase === "running" ? 1 : 2;

  function start(body: CreateJobBody, retried = false) {
    setProblem(null);
    setRun({ phase: "starting" });
    // One key per click; the API client retries a network error with it (rule 6).
    api.createJob(body, newKey()).then(
      ({ job, cached }) => {
        if (job.status === "COMPLETED") setRun({ phase: "done", job, cached });
        else follow(job, setRun);
        void client.invalidateQueries({ queryKey: tryOnKey(user?.id, "quota") });
      },
      (refused: unknown) => {
        setRun(IDLE);
        if (refused instanceof ApiError && refused.code === "QUOTA_EXCEEDED") {
          void quota.refetch();
        }
        if (!refusal(refused, retried ? null : () => start(body, true))) setProblem(refused);
      },
    );
  }

  function runAll() {
    if (!photo || untriable) return;
    start({
      kind: variants.length > 1 ? "SET_IMAGE" : "IMAGE",
      photo_id: photo,
      variant_ids: variants as string[],
    });
  }

  function runOne(index: number) {
    if (!photo || !variants[index]) return;
    start({ kind: "IMAGE", photo_id: photo, variant_ids: [variants[index]] });
  }

  const resetAt = quota.data ? format.dateTime(new Date(quota.data.reset_at), {
    dateStyle: "short",
    timeStyle: "short",
  }) : "";

  return (
    <div className="flex flex-col gap-4">
      <ol aria-label={t("box.steps")} className="grid grid-cols-3 border border-border text-center text-caption">
        {(["choose", "running", "result"] as const).map((name, index) => (
          <li
            key={name}
            aria-current={index === step ? "step" : undefined}
            className={cn(
              "px-2 py-2",
              index === step ? "bg-foreground text-white" : "text-muted",
              index > 0 && "border-l border-border",
            )}
          >
            {t(`box.step.${name}`)}
          </li>
        ))}
      </ol>

      {quota.data && settings ? (
        <p className="text-small">
          {t(quota.data.video_available ? "box.quota" : "box.quotaImages", {
            image: quota.data.image_remaining,
            imageLimit: settings.dailyImageQuota,
            video: quota.data.video_remaining,
            videoLimit: settings.dailyVideoQuota,
          })}
        </p>
      ) : null}

      <div className="grid gap-6 md:grid-cols-2">
        <div className="flex flex-col gap-4">
          <GarmentList
            garments={garments}
            colorOf={colorOf}
            disabled={busy}
            onColor={(index, color) => setColors({ ...colors, [index]: color })}
          />
          <PhotoPicker value={photo} onChange={setPhoto} disabled={busy} />
        </div>

        <div className="flex flex-col gap-3">
          {run.phase === "idle" || run.phase === "starting" ? (
            <>
              <Button
                onClick={runAll}
                disabled={!photo || untriable || noQuota || busy || tryOn?.paused}
                aria-busy={run.phase === "starting"}
              >
                {tryOn?.paused
                  ? t("entry.paused")
                  : run.phase === "starting"
                    ? t("run.starting")
                    : variants.length > 1
                      ? t("run.startSet")
                      : t("run.start")}
              </Button>
              {noQuota ? (
                <p className="text-caption text-warning">{t("run.locked", { time: resetAt })}</p>
              ) : !photo ? (
                <p className="text-caption text-muted">{t("run.noPhoto")}</p>
              ) : null}
              {untriable ? <p className="text-caption text-muted">{t("box.noColor")}</p> : null}
            </>
          ) : null}

          {run.phase === "running" ? (
            <div role="status" className="flex flex-col gap-2 bg-ai-light p-4 text-small">
              <p className="font-medium text-ai-dark">
                {t(run.status === "PROCESSING" ? "progress.PROCESSING" : "progress.PENDING")}
              </p>
              <p className="text-caption text-muted">{t("progress.hint")}</p>
            </div>
          ) : null}

          {run.phase === "slow" ? <Banner tone="info">{t("progress.slow")}</Banner> : null}

          {run.phase === "failed" ? (
            <div className="flex flex-col gap-2">
              <Banner tone="danger">
                {errorMessage(errors, new ApiError(run.code, 0))} {t("failed.refunded")}
              </Banner>
              {garments.length > 1 ? (
                <div className="flex flex-col gap-2">
                  <p className="text-caption text-muted">{t("failed.setHint")}</p>
                  {garments.map((garment, index) => (
                    <Button
                      key={garment.product.id}
                      variant="outline"
                      size="sm"
                      disabled={!variants[index] || noQuota}
                      onClick={() => runOne(index)}
                    >
                      {t("failed.single", { name: garment.product.name })}
                    </Button>
                  ))}
                </div>
              ) : (
                <Button variant="outline" size="sm" onClick={() => setRun(IDLE)}>
                  {t("failed.retry")}
                </Button>
              )}
            </div>
          ) : null}

          {run.phase === "done" ? (
            <TryOnResult
              job={run.job}
              cached={run.cached}
              garments={garments.map((garment, index) => ({
                slug: garment.product.slug,
                name: garment.product.name,
                color: colorOf(index) ?? "",
              }))}
              videoLeft={quota.data?.video_remaining}
              videoAvailable={quota.data?.video_available ?? true}
              onAgain={() => setRun(IDLE)}
            />
          ) : null}

          {problem ? (
            <Banner tone="danger">
              {errorMessage(errors, problem)}
              {problem instanceof ApiError &&
              problem.code === "QUOTA_EXCEEDED" &&
              typeof problem.problem.reset_at === "string"
                ? ` ${t("run.resetAt", {
                    time: format.dateTime(new Date(problem.problem.reset_at), {
                      dateStyle: "short",
                      timeStyle: "short",
                    }),
                  })}`
                : null}
            </Banner>
          ) : null}

          {webcam.data?.available && run.phase === "idle" ? (
            <Button variant="link" size="inline" className="self-start" onClick={onWebcam}>
              {t("entry.webcam")}
            </Button>
          ) : null}
          <p className="text-caption text-muted">
            {t("photos.retention", { days: settings?.retentionDays ?? 30 })}
          </p>
        </div>
      </div>
    </div>
  );
}

/** "Sản phẩm thử": each garment with the colours it can be tried on in (rule 2). */
export function GarmentList({
  garments,
  colorOf,
  disabled,
  onColor,
}: {
  garments: Garment[];
  colorOf: (index: number) => string | null;
  disabled: boolean;
  onColor: (index: number, color: string) => void;
}) {
  const t = useTranslations("tryon.box");
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-small font-medium">{t("product")}</h3>
      <ul className="flex flex-col gap-3">
        {garments.map((garment, index) => {
          const color = colorOf(index);
          const photo = garment.product.images.find(
            (image) => image.color === color || image.color === null,
          );
          return (
            <li key={garment.product.id} className="flex gap-3">
              <div className="relative h-20 w-16 shrink-0 bg-image">
                {photo ? (
                  // eslint-disable-next-line @next/next/no-img-element -- a small catalog photo
                  <img src={photo.url} alt="" className="size-full object-contain" />
                ) : null}
              </div>
              <div className="flex min-w-0 flex-col gap-1">
                <p className="text-small font-medium wrap-anywhere">{garment.product.name}</p>
                {garment.colors.length > 1 ? (
                  <label className="flex flex-col gap-1 text-caption">
                    <span>{t("colorOf", { name: garment.product.name })}</span>
                    <select
                      value={color ?? ""}
                      disabled={disabled}
                      onChange={(event) => onColor(index, event.target.value)}
                      className="h-9 border border-border bg-background px-2 text-small"
                    >
                      {garment.colors.map((option) => (
                        <option key={option} value={option}>
                          {option}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : color ? (
                  <p className="text-caption text-muted">{t("color", { color })}</p>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
