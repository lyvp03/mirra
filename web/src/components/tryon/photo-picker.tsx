"use client";

// "Ảnh của bạn" of S21 (UC12.2; plan C10 rule 9): a saved photo, or a new one checked here for
// its size and type before it is sent; ai-service checks it again (one person, the whole body).
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ImagePlus, Trash2 } from "lucide-react";
import Image from "next/image";
import { useLocale, useTranslations } from "next-intl";
import { useId, useRef, useState, type ChangeEvent } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { useTryOnApi } from "@/lib/tryon/api";
import { tryOnKey, usePhotos } from "@/lib/tryon/queries";
import type { TryOnPhoto } from "@/lib/tryon/schemas";
import { cn } from "@/lib/utils";

import { PhotoDeleteDialog } from "./photo-delete";
import { useRefusal } from "./refusal";

export const MAX_PHOTO_BYTES = 5 * 1024 * 1024;
export const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp"];
/** B5 4-1: three saved photos at most. */
export const MAX_PHOTOS = 3;

/** The code a file is refused with before it is sent, if any. */
export function checkPhotoFile(file: File): string | null {
  if (!PHOTO_TYPES.includes(file.type)) return "UNSUPPORTED_FILE_TYPE";
  if (file.size > MAX_PHOTO_BYTES) return "FILE_TOO_LARGE";
  return null;
}

export function PhotoPicker({
  value,
  onChange,
  disabled,
}: {
  value: string | null;
  onChange: (id: string | null) => void;
  disabled?: boolean;
}) {
  const t = useTranslations("tryon.photos");
  const errors = useTranslations("errors");
  const locale = useLocale();
  const api = useTryOnApi();
  const client = useQueryClient();
  const { user } = useSession();
  const refusal = useRefusal();
  const photos = usePhotos();
  const input = useRef<HTMLInputElement>(null);
  const inputId = useId();
  const [problem, setProblem] = useState<unknown>(null);
  const [deleting, setDeleting] = useState<TryOnPhoto | null>(null);
  const broken = useRef(false);

  const upload = useMutation({
    mutationFn: (file: File) => api.uploadPhoto(file),
    onSuccess: (photo) => {
      client.setQueryData<TryOnPhoto[]>(tryOnKey(user?.id, "photos"), (list) => [
        photo,
        ...(list ?? []).filter((item) => item.id !== photo.id),
      ]);
      onChange(photo.id);
    },
  });

  function send(file: File, retried = false) {
    setProblem(null);
    upload.mutate(file, {
      onError: (error) => {
        if (!refusal(error, retried ? null : () => send(file, true))) setProblem(error);
      },
    });
  }

  function picked(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ""; // the same file may be chosen again
    if (!file) return;
    const code = checkPhotoFile(file);
    if (code) {
      setProblem(new ApiError(code, 0));
      return;
    }
    send(file);
  }

  const list = photos.data ?? [];
  const code = problem instanceof ApiError ? problem.code : null;
  const full = code === "PHOTO_LIMIT_REACHED" || list.length >= MAX_PHOTOS;
  // D7: the reasons are written in Vietnamese; English readers get the guide.
  const said = problem instanceof ApiError ? problem.problem.detail : null;
  const detail =
    code === "INVALID_PERSON_PHOTO" && locale === "vi" && typeof said === "string" && said
      ? said
      : null;

  return (
    <section aria-labelledby={`${inputId}-title`} className="flex flex-col gap-3">
      <h3 id={`${inputId}-title`} className="text-small font-semibold">
        {t("title")}
      </h3>
      {photos.error ? (
        <Banner tone="danger">{errorMessage(errors, photos.error)}</Banner>
      ) : null}
      {list.length ? (
        <div role="radiogroup" aria-label={t("saved")} className="flex flex-wrap gap-2">
          {list.map((photo, index) => (
            <div key={photo.id} className="relative">
              <button
                type="button"
                role="radio"
                aria-checked={value === photo.id}
                aria-label={t("choose", { n: index + 1 })}
                disabled={disabled}
                onClick={() => onChange(photo.id)}
                className={cn(
                  "relative block h-28 w-22 border bg-image disabled:opacity-50",
                  value === photo.id ? "border-2 border-foreground" : "border-border",
                )}
              >
                <Image
                  src={photo.url}
                  alt=""
                  fill
                  unoptimized
                  className="object-cover"
                  onError={() => {
                    // A signed address that ran out: read the list again, once (rule 17).
                    if (broken.current) return;
                    broken.current = true;
                    void photos.refetch();
                  }}
                />
              </button>
              {full ? (
                <Button
                  variant="outline"
                  size="sm"
                  className="mt-1 w-22 px-0"
                  aria-label={t("deleteOf", { n: index + 1 })}
                  onClick={() => setDeleting(photo)}
                >
                  <Trash2 aria-hidden className="size-4" />
                  {t("delete")}
                </Button>
              ) : null}
            </div>
          ))}
        </div>
      ) : photos.isPending ? null : (
        <p className="text-caption text-muted">{t("empty")}</p>
      )}

      {list.length < MAX_PHOTOS ? (
        <div className="flex flex-col gap-1">
          <input
            ref={input}
            id={inputId}
            type="file"
            accept={PHOTO_TYPES.join(",")}
            className="sr-only"
            disabled={disabled || upload.isPending}
            onChange={picked}
          />
          <Button
            variant="outline"
            className="self-start"
            disabled={disabled || upload.isPending}
            aria-busy={upload.isPending}
            onClick={() => input.current?.click()}
          >
            <ImagePlus aria-hidden className="size-4" />
            {upload.isPending ? t("uploading") : t("upload")}
          </Button>
          <label htmlFor={inputId} className="text-caption text-muted">
            {t("uploadHint")}
          </label>
        </div>
      ) : null}
      <p className="text-caption text-muted">{t("guide")}</p>

      {problem ? (
        <Banner tone="danger">
          {code === "PHOTO_LIMIT_REACHED"
            ? t("limit", { max: MAX_PHOTOS })
            : (detail ?? errorMessage(errors, problem))}
          {code === "INVALID_PERSON_PHOTO" ? ` ${t("guide")}` : null}
        </Banner>
      ) : null}
      {deleting ? (
        <PhotoDeleteDialog
          photo={deleting}
          onClose={() => setDeleting(null)}
          onDeleted={(id) => {
            if (value === id) onChange(null);
            setProblem(null);
          }}
        />
      ) : null}
    </section>
  );
}
