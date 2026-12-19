"use client";

import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useEffect, useId, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { useCatalogAdminApi } from "@/lib/admin/catalog";
import {
  DRAFT_NOTE_MAX,
  DRAFT_PHOTOS_MAX,
  draftPhotoProblems,
  IMAGE_TYPES,
  imageProblems,
} from "@/lib/admin/catalog-forms";
import type { ProductDraft } from "@/lib/admin/catalog-schemas";
import { previewUrl, readImageSize, revokePreview, type PixelSize } from "@/lib/admin/image-file";
import { ApiError, errorMessage } from "@/lib/api";

import { EditorSection, TextAreaField } from "./fields";

/** A picked photo with what the browser read of it. */
export type DraftPhoto = { file: File; pixels: PixelSize | null; preview: string };

/** Whether a draft photo may also become a product photo (4:5, big enough; D13). */
export const reusable = (photo: DraftPhoto) => imageProblems(photo.file, photo.pixels).length === 0;

/**
 * "Tạo nháp từ ảnh" of A04 (UC18): 1–4 photos and a note go to ai-service
 * (`POST /ai/v1/product-drafts`, multipart); the answer fills the form for the staff member to
 * check. Nothing is stored until the product is created.
 */
export function DraftPanel({
  onDraft,
}: {
  /** The draft and the photos it was made from. */
  onDraft: (draft: ProductDraft, photos: DraftPhoto[]) => void;
}) {
  const t = useTranslations("admin.products.draft");
  const v = useTranslations("admin.products.validation");
  const p = useTranslations("admin.products.images.problems");
  const errors = useTranslations("errors");
  const api = useCatalogAdminApi();
  const id = useId();
  const [photos, setPhotos] = useState<DraftPhoto[]>([]);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState<"tooMany" | "none" | null>(null);
  const draft = useMutation({
    mutationFn: () => api.draft(photos.map((photo) => photo.file), note.trim()),
    onSuccess: (answer) => onDraft(answer, photos),
  });

  // The previews live as long as their photo is picked.
  useEffect(() => () => photos.forEach((photo) => revokePreview(photo.preview)), [photos]);

  async function pick(files: FileList | null) {
    const picked = Array.from(files ?? []);
    draft.reset();
    if (picked.length > DRAFT_PHOTOS_MAX) {
      setPhotos([]);
      setProblem("tooMany");
      return;
    }
    setProblem(null);
    const read = await Promise.all(
      picked.map(async (file) => ({ file, pixels: await readImageSize(file), preview: previewUrl(file) })),
    );
    setPhotos(read);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (draft.isPending) return;
    if (!photos.length) {
      setProblem((current) => current ?? "none");
      return;
    }
    if (photos.some((photo) => draftPhotoProblems(photo.file).length) || [...note].length > DRAFT_NOTE_MAX) return;
    draft.mutate();
  }

  const noteTooLong = [...note].length > DRAFT_NOTE_MAX;
  return (
    <EditorSection id="draft" title={t("title")} text={t("text")}>
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <div className="flex flex-col gap-1.5">
          <label htmlFor={`${id}-files`} className="text-small font-medium">
            {t("photos")}
          </label>
          <input
            id={`${id}-files`}
            type="file"
            multiple
            accept={IMAGE_TYPES.join(",")}
            aria-invalid={problem ? true : undefined}
            aria-describedby={problem ? `${id}-files-error` : undefined}
            onChange={(event) => void pick(event.target.files)}
            className="text-small file:mr-3 file:h-9 file:border file:border-foreground file:bg-background file:px-4"
          />
          {problem ? (
            <p id={`${id}-files-error`} className="text-caption text-danger">
              {t(problem)}
            </p>
          ) : null}
        </div>
        {photos.length ? (
          <ul aria-label={t("picked")} className="flex flex-wrap gap-3">
            {photos.map((photo) => {
              const problems = draftPhotoProblems(photo.file);
              return (
                <li key={photo.preview} className="flex w-24 flex-col gap-1">
                  <div className="relative aspect-product w-24 bg-image">
                    {/* A local preview (`blob:`); there is nothing to optimise. */}
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={photo.preview} alt={photo.file.name} className="size-full object-contain" />
                  </div>
                  {problems.map((key) => (
                    <span key={key} className="text-caption text-danger">
                      {p(key)}
                    </span>
                  ))}
                  <button
                    type="button"
                    aria-label={t("remove", { name: photo.file.name })}
                    onClick={() => setPhotos((current) => current.filter((other) => other !== photo))}
                    className="self-start text-caption underline underline-offset-4"
                  >
                    ×
                  </button>
                </li>
              );
            })}
          </ul>
        ) : null}
        <TextAreaField
          label={t("note")}
          value={note}
          rows={2}
          placeholder={t("noteHint")}
          onChange={(event) => setNote(event.target.value)}
          error={noteTooLong ? v("noteTooLong") : undefined}
        />
        {draft.error ? (
          <Banner tone="danger">
            {/* The shared text speaks of try-on photos; here it is a product photo with a person. */}
            {draft.error instanceof ApiError && draft.error.code === "INVALID_PERSON_PHOTO"
              ? t("personPhoto")
              : errorMessage(errors, draft.error)}
          </Banner>
        ) : null}
        <div>
          <Button type="submit" variant="outline" disabled={draft.isPending} aria-busy={draft.isPending}>
            <Badge tone="ai">{draft.isPending ? t("submitting") : t("submit")}</Badge>
          </Button>
        </div>
      </form>
    </EditorSection>
  );
}
