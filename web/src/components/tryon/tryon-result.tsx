"use client";

// The result of S21 (plan C10 rule 10, ADR 0029 D8): the picture, "Thêm vào giỏ" with the size
// asked only now, "Tạo video" (UC13) followed on the same stream, "Tải ảnh" with "Đã lưu vào
// lịch sử" (results are kept automatically), "Thử ảnh khác".
import { useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import Image from "next/image";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { SizeChoice } from "@/components/cart/size-choice";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { newKey, useTryOnApi } from "@/lib/tryon/api";
import { tryOnKey } from "@/lib/tryon/queries";
import type { TryOnJob } from "@/lib/tryon/schemas";

import { useJobFollower, type Run } from "./use-job";
import { useRefusal } from "./refusal";

export type ResultGarment = { slug: string; name: string; color: string };

/** A signed result address, read again once when it no longer loads (rule 17). */
export function useFreshResult(job: TryOnJob) {
  const api = useTryOnApi();
  const [url, setUrl] = useState(job.result_url ?? null);
  const retried = useRef(false);
  return {
    url,
    onError: () => {
      if (retried.current) return;
      retried.current = true;
      void api.getJob(job.id).then(
        (fresh) => setUrl(fresh.result_url ?? null),
        () => {},
      );
    },
  };
}

export function TryOnResult({
  job,
  cached,
  garments,
  videoLeft,
  videoAvailable = true,
  onAgain,
}: {
  job: TryOnJob;
  cached: boolean;
  garments: ResultGarment[];
  /** Videos left today, when known. */
  videoLeft: number | undefined;
  /** False when the provider makes no videos (ADR 0041): the video part is left out. */
  videoAvailable?: boolean;
  onAgain: () => void;
}) {
  const t = useTranslations("tryon.result");
  const errors = useTranslations("errors");
  const api = useTryOnApi();
  const refusal = useRefusal();
  const follow = useJobFollower();
  const client = useQueryClient();
  const { user } = useSession();
  const picture = useFreshResult(job);
  const [adding, setAdding] = useState(false);
  const [video, setVideo] = useState<Run>({ phase: "idle" });
  const [problem, setProblem] = useState<unknown>(null);
  const name = garments.map((garment) => garment.name).join(" + ");

  function makeVideo(retried = false) {
    setProblem(null);
    setVideo({ phase: "starting" });
    api.createVideo(job.id, newKey()).then(
      (started) => {
        if (started.status === "COMPLETED") setVideo({ phase: "done", job: started, cached: true });
        else follow(started, setVideo);
        void client.invalidateQueries({ queryKey: tryOnKey(user?.id, "quota") });
      },
      (refused: unknown) => {
        setVideo({ phase: "idle" });
        if (!refusal(refused, retried ? null : () => makeVideo(true))) setProblem(refused);
      },
    );
  }

  return (
    <section aria-label={t("title")} className="flex flex-col gap-3">
      <div className="relative aspect-product bg-image">
        {picture.url ? (
          <Image
            src={picture.url}
            alt={t("alt", { name })}
            fill
            unoptimized
            className="object-contain"
            onError={picture.onError}
          />
        ) : null}
        <Badge tone="ai" className="absolute top-2 left-2">
          {t("aiBadge")}
        </Badge>
      </div>
      <p className="text-caption text-muted">{t("aiNote")}</p>
      {cached ? <Banner tone="info">{t("cached")}</Banner> : null}

      {adding ? (
        <SizeChoice
          items={garments.map((garment) => ({
            variant_id: null,
            product_slug: garment.slug,
            name: garment.name,
            color: garment.color,
          }))}
          onCancel={() => setAdding(false)}
        />
      ) : (
        <Button onClick={() => setAdding(true)}>{t("addToCart")}</Button>
      )}

      <div className="grid grid-cols-2 gap-2">
        {picture.url ? (
          <Button asChild variant="outline" size="sm">
            <a href={picture.url} download target="_blank" rel="noopener noreferrer">
              <Download aria-hidden className="size-4" />
              {t("download")}
            </a>
          </Button>
        ) : null}
        <Button variant="outline" size="sm" onClick={onAgain}>
          {t("again")}
        </Button>
      </div>
      <p className="text-caption text-success">{t("saved")}</p>

      {videoAvailable ? (
        <VideoPart run={video} name={name} left={videoLeft} onStart={() => makeVideo()} />
      ) : null}
      {problem ? <Banner tone="danger">{errorMessage(errors, problem)}</Banner> : null}
    </section>
  );
}

function VideoPart({
  run,
  name,
  left,
  onStart,
}: {
  run: Run;
  name: string;
  left: number | undefined;
  onStart: () => void;
}) {
  const t = useTranslations("tryon");
  const errors = useTranslations("errors");
  if (run.phase === "done") return <ResultVideo job={run.job} name={name} />;
  if (run.phase === "running") {
    return (
      <p role="status" className="bg-ai-light p-3 text-small text-ai-dark">
        {t("progress.video")}
      </p>
    );
  }
  if (run.phase === "slow") return <Banner tone="info">{t("progress.slow")}</Banner>;
  const none = left !== undefined && left <= 0;
  return (
    <div className="flex flex-col gap-2">
      {run.phase === "failed" ? (
        <Banner tone="danger">
          {errorMessage(errors, new ApiError(run.code, 0))} {t("failed.refunded")}
        </Banner>
      ) : null}
      <Button
        variant="outline"
        disabled={none || run.phase === "starting"}
        aria-busy={run.phase === "starting"}
        onClick={onStart}
      >
        {run.phase === "starting" ? t("run.starting") : t("result.video")}
      </Button>
      {none ? <p className="text-caption text-warning">{t("result.noVideo")}</p> : null}
    </div>
  );
}

export function ResultVideo({
  job,
  name,
  download = true,
}: {
  job: TryOnJob;
  name: string;
  /** The download button under the video; a caller that sets it elsewhere turns it off. */
  download?: boolean;
}) {
  const t = useTranslations("tryon.result");
  const video = useFreshResult(job);
  if (!video.url) return null;
  return (
    <div className="flex flex-col gap-2">
      <video
        src={video.url}
        controls
        playsInline
        aria-label={t("videoLabel", { name })}
        onError={video.onError}
        className="aspect-product w-full bg-image"
      />
      {download ? <DownloadVideo url={video.url} className="self-start" /> : null}
    </div>
  );
}

export function DownloadVideo({ url, className }: { url: string; className?: string }) {
  const t = useTranslations("tryon.result");
  return (
    <Button asChild variant="outline" size="sm" className={className}>
      <a href={url} download target="_blank" rel="noopener noreferrer">
        <Download aria-hidden className="size-4" />
        {t("downloadVideo")}
      </a>
    </Button>
  );
}
