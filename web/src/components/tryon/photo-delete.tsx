"use client";

// "Xóa ảnh" with its confirmation (S21 rule 9, S23 rule 18): the photo and every result made
// from it go (B5 4-1 `DELETE /tryon/photos/{id}`).
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Modal, ModalClose } from "@/components/ui/modal";
import { errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { useTryOnApi } from "@/lib/tryon/api";
import { tryOnKey } from "@/lib/tryon/queries";
import type { TryOnPhoto } from "@/lib/tryon/schemas";

export function PhotoDeleteDialog({
  photo,
  onClose,
  onDeleted,
}: {
  photo: TryOnPhoto;
  onClose: () => void;
  onDeleted?: (id: string) => void;
}) {
  const t = useTranslations("tryon.photos");
  const errors = useTranslations("errors");
  const api = useTryOnApi();
  const client = useQueryClient();
  const { user } = useSession();
  const remove = useMutation({
    mutationFn: () => api.deletePhoto(photo.id),
    onSuccess: () => {
      client.setQueryData<TryOnPhoto[]>(tryOnKey(user?.id, "photos"), (list) =>
        list?.filter((item) => item.id !== photo.id),
      );
      // Results made from it are gone from the history too.
      void client.invalidateQueries({ queryKey: tryOnKey(user?.id, "history") });
      onDeleted?.(photo.id);
      onClose();
    },
  });
  return (
    <Modal
      open
      above
      onOpenChange={(open) => !open && !remove.isPending && onClose()}
      title={t("deleteTitle")}
      description={t("deleteText")}
    >
      {remove.error ? <Banner tone="danger">{errorMessage(errors, remove.error)}</Banner> : null}
      <div className="flex flex-wrap justify-end gap-3">
        <ModalClose asChild>
          <Button variant="outline" disabled={remove.isPending}>
            {t("keep")}
          </Button>
        </ModalClose>
        <Button
          disabled={remove.isPending}
          aria-busy={remove.isPending}
          onClick={() => remove.mutate()}
        >
          {remove.isPending ? t("deleting") : t("deleteConfirm")}
        </Button>
      </div>
    </Modal>
  );
}
