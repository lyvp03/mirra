"use client";

import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useEffect, useId, useState, type FormEvent } from "react";

import { ProductPhoto } from "@/components/shop/product-photo";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { problemList, useCatalogAdminApi, useProductCache } from "@/lib/admin/catalog";
import {
  IMAGE_TYPES,
  imageGroups,
  imageProblems,
  IMAGES_PER_COLOUR_MAX,
  type ImageGroup,
  type ImageProblem,
} from "@/lib/admin/catalog-forms";
import {
  IMAGE_KINDS,
  type AdminImage,
  type AdminProduct,
  type ImageKind,
  type ImagePatch,
} from "@/lib/admin/catalog-schemas";
import { previewUrl, readImageSize, revokePreview, type PixelSize } from "@/lib/admin/image-file";
import { ApiError, errorMessage } from "@/lib/api";

import { ConfirmDialog, EditorSection } from "./fields";

/** The value of "every colour" in a `<select>`. */
const ALL = "";

/**
 * "Ảnh" of A04 (UC17.2): the photos per colour and for every colour, in their order, each with
 * its kind and the try-on reference marked (ADR 0003 §5, decided by core); a colour without a
 * reference is flagged. Photos are checked here before they are sent (D9) and core checks again.
 */
export function ImagesSection({ product }: { product: AdminProduct }) {
  const t = useTranslations("admin.products.images");
  const errors = useTranslations("errors");
  const tryOn = useTranslations("admin.products.tryOn");
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const [done, setDone] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<AdminImage | null>(null);
  const change = useMutation({
    mutationFn: ({ image, body }: { image: AdminImage; body: ImagePatch }) => api.updateImage(image.id, body),
    onSettled: () => cache.refresh(),
  });
  const remove = useMutation({
    mutationFn: (image: AdminImage) => api.deleteImage(image.id),
    onSuccess: () => {
      setDeleting(null);
      setDone(t("deleted"));
      cache.refresh();
    },
  });
  const groups = imageGroups(product);
  const colours = product.colours.map((colour) => colour.color);

  const refusal = (error: unknown) => {
    if (!error) return null;
    const colors = problemList(error, "colors");
    return error instanceof ApiError && error.code === "FLAT_LAY_REQUIRED" && colors.length
      ? `${errorMessage(errors, error)} ${tryOn("missing", { colors: colors.join(", ") })}`
      : errorMessage(errors, error);
  };
  return (
    <EditorSection id="images" title={t("title")} text={t("text")}>
      {done ? <Banner tone="info">{done}</Banner> : null}
      {change.error ? <Banner tone="danger">{refusal(change.error)}</Banner> : null}
      {groups.map((group) => (
        <Group
          key={group.color ?? ALL}
          product={product}
          group={group}
          colours={colours}
          busy={change.isPending}
          onChange={(image, body) => {
            setDone(null);
            change.mutate({ image, body });
          }}
          onDelete={(image) => {
            remove.reset();
            setDeleting(image);
          }}
          onUploaded={() => setDone(t("uploaded"))}
        />
      ))}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        title={t("deleteTitle")}
        description={t("deleteText")}
        confirm={t("deleteConfirm")}
        pending={remove.isPending}
        error={remove.error}
        errorText={refusal(remove.error)}
        onConfirm={() => deleting && remove.mutate(deleting)}
      />
    </EditorSection>
  );
}

function Group({
  product,
  group,
  colours,
  busy,
  onChange,
  onDelete,
  onUploaded,
}: {
  product: AdminProduct;
  group: ImageGroup;
  colours: string[];
  busy: boolean;
  onChange: (image: AdminImage, body: ImagePatch) => void;
  onDelete: (image: AdminImage) => void;
  onUploaded: () => void;
}) {
  const t = useTranslations("admin.products.images");
  const id = useId();
  const name = group.color === null ? t("allColours") : group.color;
  const title = group.color === null ? t("groupAll") : t("group", { color: group.color });
  return (
    <section aria-labelledby={`${id}-title`} className="flex flex-col gap-3 border-t border-border pt-4">
      <h3 id={`${id}-title`} className="flex items-center gap-2 text-small font-semibold">
        {group.hex ? <span aria-hidden className="inline-block size-4 border border-border" style={{ backgroundColor: group.hex }} /> : null}
        {title}
      </h3>
      {group.missingReference ? (
        <p className="bg-warning/10 px-3 py-2 text-small text-warning">{t("missingReference", { color: name })}</p>
      ) : null}
      {group.images.length ? (
        <ol className="flex flex-wrap gap-4">
          {group.images.map((image, index) => {
            const n = index + 1;
            const label = { n, group: name };
            return (
              <li key={image.id} className="flex w-36 flex-col gap-2">
                <div className="relative aspect-product w-36 bg-image">
                  <ProductPhoto src={image.url} alt={t("photoOf", label)} />
                  {image.is_tryon_reference ? (
                    <span className="absolute top-1 left-1 rounded-badge bg-badge px-1.5 py-0.5 text-micro font-semibold text-white">
                      {t("reference")}
                    </span>
                  ) : null}
                </div>
                <select
                  aria-label={t("kindOf", label)}
                  value={image.kind}
                  disabled={busy}
                  onChange={(event) => onChange(image, { kind: event.target.value as ImageKind })}
                  className="h-9 border border-border bg-background px-2 text-small"
                >
                  {IMAGE_KINDS.map((kind) => (
                    <option key={kind} value={kind}>
                      {t(`kinds.${kind}`)}
                    </option>
                  ))}
                </select>
                <select
                  aria-label={t("colourOf", label)}
                  value={image.color ?? ALL}
                  disabled={busy}
                  onChange={(event) => onChange(image, { color: event.target.value === ALL ? null : event.target.value })}
                  className="h-9 border border-border bg-background px-2 text-small"
                >
                  {[...new Set([...colours, ...(image.color ? [image.color] : [])])].map((colour) => (
                    <option key={colour} value={colour}>
                      {colour}
                    </option>
                  ))}
                  <option value={ALL}>{t("allColours")}</option>
                </select>
                <div className="flex gap-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    className="px-2"
                    aria-label={t("upOf", label)}
                    disabled={busy || index === 0}
                    onClick={() => onChange(image, { position: group.images[index - 1].position })}
                  >
                    {t("up")}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    className="px-2"
                    aria-label={t("downOf", label)}
                    disabled={busy || index === group.images.length - 1}
                    onClick={() => onChange(image, { position: group.images[index + 1].position })}
                  >
                    {t("down")}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    className="px-2"
                    aria-label={t("deleteOf", label)}
                    onClick={() => onDelete(image)}
                  >
                    {t("delete")}
                  </Button>
                </div>
              </li>
            );
          })}
        </ol>
      ) : (
        <p className="text-small text-muted">{t("empty")}</p>
      )}
      <Upload product={product} group={group} name={name} onUploaded={onUploaded} />
    </section>
  );
}

type Picked = { file: File; pixels: PixelSize | null; preview: string; problems: ImageProblem[] };

/** One photo for this group: checked, previewed, then `POST .../images` (multipart). */
function Upload({
  product,
  group,
  name,
  onUploaded,
}: {
  product: AdminProduct;
  group: ImageGroup;
  name: string;
  onUploaded: () => void;
}) {
  const t = useTranslations("admin.products.images");
  const errors = useTranslations("errors");
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const id = useId();
  const [picked, setPicked] = useState<Picked | null>(null);
  const [kind, setKind] = useState<ImageKind>(group.missingReference ? "FLAT_LAY" : "MODEL");
  // The input is drawn anew after an upload, so the same file can be picked again.
  const [round, setRound] = useState(0);
  const upload = useMutation({
    mutationFn: (file: File) => api.uploadImage(product.id, { file, kind, color: group.color }),
    onSuccess: () => {
      setPicked(null);
      setRound((current) => current + 1);
      onUploaded();
      cache.refresh();
    },
  });
  const full = group.images.length >= IMAGES_PER_COLOUR_MAX;

  useEffect(() => (picked ? () => revokePreview(picked.preview) : undefined), [picked]);

  async function pick(file: File | undefined) {
    upload.reset();
    if (!file) {
      setPicked(null);
      return;
    }
    const pixels = await readImageSize(file);
    setPicked({ file, pixels, preview: previewUrl(file), problems: imageProblems(file, pixels) });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!picked || picked.problems.length || upload.isPending || full) return;
    upload.mutate(picked.file);
  }

  if (full) return <p className="text-caption text-muted">{t("full")}</p>;
  return (
    <form noValidate onSubmit={submit} className="flex flex-wrap items-start gap-4">
      <div className="flex flex-col gap-1.5">
        <label htmlFor={`${id}-file`} className="text-caption font-medium">
          {t("fileFor", { group: name })}
        </label>
        <input
          key={round}
          id={`${id}-file`}
          type="file"
          accept={IMAGE_TYPES.join(",")}
          aria-invalid={picked?.problems.length ? true : undefined}
          aria-describedby={picked?.problems.length ? `${id}-problems` : undefined}
          onChange={(event) => void pick(event.target.files?.[0])}
          className="text-small file:mr-3 file:h-9 file:border file:border-foreground file:bg-background file:px-4"
        />
        {picked?.problems.length ? (
          <ul id={`${id}-problems`} className="text-caption text-danger">
            {picked.problems.map((problem) => (
              <li key={problem}>{t(`problems.${problem}`)}</li>
            ))}
          </ul>
        ) : null}
      </div>
      {picked ? (
        <figure className="flex w-24 flex-col gap-1">
          <div className="relative aspect-product w-24 bg-image">
            {/* A local preview (`blob:`), never cropped; there is nothing to optimise. */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={picked.preview} alt={t("preview")} className="size-full object-contain" />
          </div>
          {picked.pixels ? (
            <figcaption className="text-caption text-muted">
              {t("pixels", { width: picked.pixels.width, height: picked.pixels.height })}
            </figcaption>
          ) : null}
        </figure>
      ) : null}
      {picked && !picked.problems.length ? (
        <div className="flex flex-col gap-2">
          <label className="flex flex-col gap-1 text-caption font-medium">
            {t("kind")}
            <select
              value={kind}
              onChange={(event) => setKind(event.target.value as ImageKind)}
              className="h-9 border border-border bg-background px-2 text-small"
            >
              {IMAGE_KINDS.map((option) => (
                <option key={option} value={option}>
                  {t(`kinds.${option}`)}
                </option>
              ))}
            </select>
          </label>
          <div className="flex gap-2">
            <Button
              type="submit"
              size="sm"
              aria-label={t("uploadFor", { group: name })}
              disabled={upload.isPending}
              aria-busy={upload.isPending}
            >
              {upload.isPending ? t("uploading") : t("upload")}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setPicked(null);
                setRound((current) => current + 1);
              }}
            >
              {t("cancel")}
            </Button>
          </div>
        </div>
      ) : null}
      {upload.error ? (
        <div className="w-full">
          <Banner tone="danger">{errorMessage(errors, upload.error)}</Banner>
        </div>
      ) : null}
    </form>
  );
}
