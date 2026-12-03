"use client";

import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { AlertDialog } from "radix-ui";
import { useId, useState, type FormEvent } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { check } from "@/lib/auth/forms";
import { useOrdersApi } from "@/lib/orders/api";
import { cancelReasonSchema, type CancelKey } from "@/lib/orders/forms";
import { CANCEL_REASON_MAX } from "@/lib/orders/schemas";
import { cn } from "@/lib/utils";

/** The reasons offered as chips (ADR 0025 D7); "other" opens a free text. */
const REASONS = ["changedMind", "wrongOrder", "betterPrice", "other"] as const;
type Reason = (typeof REASONS)[number];

/**
 * "Hủy đơn" and its dialog (UC10): a reason, then `POST /orders/{code}/cancel`; the caller reads
 * the order again. A refusal (`CANNOT_CANCEL`: the shop confirmed it meanwhile) is shown by its
 * code and the order is read again too.
 */
export function CancelOrder({
  code,
  orderToken = null,
  onCancelled,
  onRefused,
}: {
  code: string;
  /** A guest's token (S10). */
  orderToken?: string | null;
  onCancelled: () => void;
  /** `CANNOT_CANCEL`: the shop confirmed the order meanwhile; the caller reads it again. */
  onRefused: (error: ApiError) => void;
}) {
  const t = useTranslations("orders.cancel");
  const errors = useTranslations("errors");
  const api = useOrdersApi();
  const id = useId();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<Reason | null>(null);
  const [other, setOther] = useState("");
  const [invalid, setInvalid] = useState<CancelKey | null>(null);
  const cancel = useMutation({
    mutationFn: (text: string) => api.cancelOrder(code, text, orderToken),
    onSuccess: () => {
      setOpen(false);
      onCancelled();
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "CANNOT_CANCEL") {
        setOpen(false);
        onRefused(error);
      }
    },
  });

  function reset(next: boolean) {
    setOpen(next);
    if (!next) return;
    setReason(null);
    setOther("");
    setInvalid(null);
    cancel.reset();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (cancel.isPending) return;
    const text = reason === null ? "" : reason === "other" ? other : t(reason);
    const checked = check(cancelReasonSchema, { reason: text });
    setInvalid((checked.errors?.reason as CancelKey | undefined) ?? null);
    if (checked.data) cancel.mutate(checked.data.reason);
  }

  const noteId = `${id}-note`;
  return (
    <AlertDialog.Root open={open} onOpenChange={reset}>
      <AlertDialog.Trigger asChild>
        <Button variant="outline">{t("action")}</Button>
      </AlertDialog.Trigger>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-30 bg-foreground/30" />
        <AlertDialog.Content className="fixed top-1/2 left-1/2 z-30 flex w-[calc(100%-2rem)] max-w-110 -translate-1/2 flex-col gap-4 bg-background p-6 shadow-float">
          <AlertDialog.Title className="text-subtitle">{t("title")}</AlertDialog.Title>
          <AlertDialog.Description className="text-small text-muted">
            {t("text", { code })}
          </AlertDialog.Description>
          <form noValidate onSubmit={submit} className="flex flex-col gap-4">
            <fieldset
              className="flex flex-col gap-2"
              aria-invalid={invalid ? true : undefined}
              aria-describedby={invalid ? noteId : undefined}
            >
              <legend className="mb-2 text-small font-medium">{t("reasons")}</legend>
              <div className="flex flex-wrap gap-2">
                {REASONS.map((option) => (
                  <label key={option} className="relative cursor-pointer">
                    {/* The radio covers its chip, unseen: a press anywhere on the chip is a press on it. */}
                    <input
                      type="radio"
                      name={`${id}-reason`}
                      value={option}
                      checked={reason === option}
                      onChange={() => setReason(option)}
                      className="peer absolute inset-0 size-full cursor-pointer opacity-0"
                    />
                    <span
                      className={cn(
                        "inline-flex min-h-9 items-center rounded-badge border border-border px-3 text-small",
                        "peer-checked:border-foreground peer-checked:bg-foreground peer-checked:text-white peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-wine",
                      )}
                    >
                      {t(option)}
                    </span>
                  </label>
                ))}
              </div>
              {reason === "other" ? (
                <div className="flex flex-col gap-1.5">
                  <label htmlFor={`${id}-other`} className="text-small font-medium">
                    {t("otherLabel")}
                  </label>
                  <textarea
                    id={`${id}-other`}
                    value={other}
                    maxLength={CANCEL_REASON_MAX}
                    rows={3}
                    onChange={(event) => setOther(event.target.value)}
                    aria-invalid={invalid ? true : undefined}
                    aria-describedby={invalid ? noteId : undefined}
                    className="w-full border border-border bg-background px-3 py-2 text-body hover:border-muted aria-invalid:border-danger"
                  />
                </div>
              ) : null}
              {invalid ? (
                <p id={noteId} className="text-caption text-danger">
                  {t(invalid)}
                </p>
              ) : null}
            </fieldset>
            {cancel.error ? (
              <Banner tone="danger">{errorMessage(errors, cancel.error)}</Banner>
            ) : null}
            <div className="flex flex-wrap justify-end gap-3">
              <AlertDialog.Cancel asChild>
                <Button variant="outline">{t("keep")}</Button>
              </AlertDialog.Cancel>
              <Button type="submit" disabled={cancel.isPending} aria-busy={cancel.isPending}>
                {cancel.isPending ? t("cancelling") : t("confirm")}
              </Button>
            </div>
          </form>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
