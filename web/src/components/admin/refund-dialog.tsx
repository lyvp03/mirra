"use client";

import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Modal, ModalClose } from "@/components/ui/modal";
import { TextField } from "@/components/ui/text-field";
import { useAdminApi } from "@/lib/admin/api";
import { NOTE_MAX, refundSchema, TXN_REF_MAX, refusedAdminFields, type AdminValidationKey } from "@/lib/admin/forms";
import type { RefundRow } from "@/lib/admin/schemas";
import { errorMessage } from "@/lib/api";
import { check } from "@/lib/auth/forms";
import { formatVnd } from "@/lib/catalog/format";

type Field = "refund_txn_ref" | "note";
const SERVER_TEXTS: Record<Field, AdminValidationKey> = {
  refund_txn_ref: "txnRefTooLong",
  note: "noteTooLong",
};

/**
 * "Đã hoàn" (UC23.2): the money went back by bank transfer outside the system; the Admin writes
 * the transaction reference and `POST /admin/payments/{id}/refund` marks the payment REFUNDED.
 */
export function RefundDialog({
  paymentId,
  code,
  amount,
  onDone,
  label,
}: {
  paymentId: string;
  code: string;
  amount: number;
  onDone: (row: RefundRow) => void;
  /** The trigger's accessible name when several triggers are on one screen. */
  label?: string;
}) {
  const t = useTranslations("admin.refundsList");
  const a = useTranslations("admin");
  const v = useTranslations("admin.validation");
  const errors = useTranslations("errors");
  const api = useAdminApi();
  const id = useId();
  const [open, setOpen] = useState(false);
  const [ref, setRef] = useState("");
  const [note, setNote] = useState("");
  const [invalid, setInvalid] = useState<Partial<Record<Field, AdminValidationKey>>>({});
  const refund = useMutation({
    mutationFn: (body: { refund_txn_ref: string; note?: string }) => api.refund(paymentId, body),
    onSuccess: (row) => {
      setOpen(false);
      onDone(row);
    },
    onError: (error) => setInvalid(refusedAdminFields(error, SERVER_TEXTS)),
  });

  function reset(next: boolean) {
    setOpen(next);
    if (!next) return;
    setRef("");
    setNote("");
    setInvalid({});
    refund.reset();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (refund.isPending) return;
    const checked = check(refundSchema, { refund_txn_ref: ref, note });
    setInvalid((checked.errors ?? {}) as Partial<Record<Field, AdminValidationKey>>);
    if (checked.data) {
      const { refund_txn_ref, note: text } = checked.data;
      refund.mutate(text ? { refund_txn_ref, note: text } : { refund_txn_ref });
    }
  }

  // A field error already explains a VALIDATION_ERROR; other refusals are shown by their code.
  const generic = refund.error && !Object.keys(invalid).length ? refund.error : null;
  return (
    <>
      <Button size="sm" aria-label={label} onClick={() => reset(true)}>
        {t("mark")}
      </Button>
      <Modal
        open={open}
        onOpenChange={reset}
        title={t("dialogTitle")}
        description={t("dialogText", { code, amount: formatVnd(amount) })}
      >
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <TextField
            label={t("ref")}
            value={ref}
            maxLength={TXN_REF_MAX}
            autoComplete="off"
            onChange={(event) => setRef(event.target.value)}
            error={invalid.refund_txn_ref ? v(invalid.refund_txn_ref) : undefined}
          />
          <div className="flex flex-col gap-1.5">
            <label htmlFor={`${id}-note`} className="text-small font-medium">
              {t("note")}
            </label>
            <textarea
              id={`${id}-note`}
              value={note}
              maxLength={NOTE_MAX}
              rows={2}
              onChange={(event) => setNote(event.target.value)}
              aria-invalid={invalid.note ? true : undefined}
              aria-describedby={invalid.note ? `${id}-note-error` : undefined}
              className="w-full border border-border bg-background px-3 py-2 text-body hover:border-muted aria-invalid:border-danger"
            />
            {invalid.note ? (
              <p id={`${id}-note-error`} className="text-caption text-danger">
                {v(invalid.note)}
              </p>
            ) : null}
          </div>
          {generic ? <Banner tone="danger">{errorMessage(errors, generic)}</Banner> : null}
          <div className="flex flex-wrap justify-end gap-3">
            <ModalClose asChild>
              <Button variant="outline">{a("close")}</Button>
            </ModalClose>
            <Button type="submit" disabled={refund.isPending} aria-busy={refund.isPending}>
              {refund.isPending ? t("submitting") : t("submit")}
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}
