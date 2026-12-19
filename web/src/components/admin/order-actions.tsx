"use client";

import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent, type ReactNode } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Modal, ModalClose } from "@/components/ui/modal";
import { TextField } from "@/components/ui/text-field";
import { useAdminApi, type ActionBody } from "@/lib/admin/api";
import {
  phoneCheckSchema,
  REASON_MAX,
  reasonSchema,
  shipSchema,
  typedReasonSchema,
  refusedAdminFields,
  TRACKING_MAX,
  type AdminValidationKey,
} from "@/lib/admin/forms";
import { isOrderAction, type AdminOrderDetail, type OrderAction } from "@/lib/admin/schemas";
import { ApiError, errorMessage } from "@/lib/api";
import { check } from "@/lib/auth/forms";
import { cn } from "@/lib/utils";

/** The message key of each action's button. */
const LABEL: Record<OrderAction, "confirm" | "ship" | "deliver" | "deliveryFailed" | "return" | "cancel"> = {
  confirm: "confirm",
  ship: "ship",
  deliver: "deliver",
  "delivery-failed": "deliveryFailed",
  return: "return",
  cancel: "cancel",
};

/** The fields core may refuse, and our text for each (its own is for developers). */
const SERVER_TEXTS: Record<string, AdminValidationKey> = {
  tracking_no: "trackingTooLong",
  reason: "reasonRequired",
  phone_call_checked: "phoneCheckRequired",
};

/** The cancel reasons offered as chips (UC20.4, UC23.1); "other" opens a free text. */
const CANCEL_REASONS = ["customerAsked", "outOfStock", "unreachable", "other"] as const;
type CancelReason = (typeof CANCEL_REASONS)[number];

type Invalid = Partial<Record<string, AdminValidationKey>>;

/**
 * The transition buttons of A02 (UC20.2–20.5, UC23.1), drawn from `detail.actions`: core has
 * already applied B6 3-3-1 to this status and this role. Confirming a guest's COD order asks for
 * the phone call (BR13); shipping asks for the tracking number; a failed delivery and a cancel
 * ask for a reason; a delivery and a return ask once more, as nobody can take them back. Every call is `POST /admin/orders/{id}/{action}` and answers the order anew.
 */
export function OrderActions({
  detail,
  onChanged,
  onRefused,
}: {
  detail: AdminOrderDetail;
  /** The order as core answered it after the action. */
  onChanged: (next: AdminOrderDetail) => void;
  /** `INVALID_TRANSITION`: the order moved on meanwhile; the caller reads it again. */
  onRefused: (error: ApiError) => void;
}) {
  const t = useTranslations("admin");
  const errors = useTranslations("errors");
  const api = useAdminApi();
  const [dialog, setDialog] = useState<OrderAction | null>(null);
  const run = useMutation({
    mutationFn: (change: ActionBody) => api.transition(detail.id, change),
    onSuccess: (next) => {
      setDialog(null);
      onChanged(next);
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "INVALID_TRANSITION") {
        setDialog(null);
        onRefused(error);
      }
    },
  });
  const actions = detail.actions.filter(isOrderAction);
  const guestCod = detail.is_guest && detail.payment.method === "COD";

  function press(action: OrderAction) {
    run.reset();
    switch (action) {
      case "confirm":
        if (guestCod) setDialog(action);
        else run.mutate({ action, body: {} });
        return;
      default:
        setDialog(action);
    }
  }

  // An INVALID_TRANSITION goes to the caller, who shows it beside the order read again.
  const refused =
    dialog === null && run.error && !(run.error instanceof ApiError && run.error.code === "INVALID_TRANSITION")
      ? run.error
      : null;
  return (
    <section aria-labelledby="order-actions" className="flex flex-col gap-3">
      <h2 id="order-actions" className="text-subtitle">
        {t("order.actions")}
      </h2>
      {actions.length ? (
        <div className="flex flex-wrap gap-3">
          {actions.map((action) => (
            <Button
              key={action}
              variant={action === "cancel" || action === "delivery-failed" ? "outline" : "default"}
              disabled={run.isPending}
              onClick={() => press(action)}
            >
              {t(`actions.${LABEL[action]}`)}
            </Button>
          ))}
        </div>
      ) : (
        <p className="text-small text-muted">{t("order.noActions")}</p>
      )}
      <p className="text-caption text-muted">{t("order.actionsHint")}</p>
      {refused ? <Banner tone="danger">{errorMessage(errors, refused)}</Banner> : null}

      <ConfirmDialog
        open={dialog === "confirm"}
        onClose={() => setDialog(null)}
        code={detail.code}
        pending={run.isPending}
        error={run.error}
        onSubmit={(body) => run.mutate({ action: "confirm", body })}
      />
      <ShipDialog
        open={dialog === "ship"}
        onClose={() => setDialog(null)}
        code={detail.code}
        pending={run.isPending}
        error={run.error}
        onSubmit={(body) => run.mutate({ action: "ship", body })}
      />
      {(["deliver", "return"] as const).map((action) => (
        <SureDialog
          key={action}
          action={action}
          open={dialog === action}
          onClose={() => setDialog(null)}
          code={detail.code}
          cod={detail.payment.method === "COD" && detail.payment.status === "UNPAID"}
          pending={run.isPending}
          error={run.error}
          onSubmit={(body) => run.mutate({ action, body })}
        />
      ))}
      <FailDialog
        open={dialog === "delivery-failed"}
        onClose={() => setDialog(null)}
        code={detail.code}
        pending={run.isPending}
        error={run.error}
        onSubmit={(body) => run.mutate({ action: "delivery-failed", body })}
      />
      <CancelDialog
        open={dialog === "cancel"}
        onClose={() => setDialog(null)}
        code={detail.code}
        paid={detail.payment.status === "PAID"}
        pending={run.isPending}
        error={run.error}
        onSubmit={(body) => run.mutate({ action: "cancel", body })}
      />
    </section>
  );
}

type DialogProps<Body> = {
  open: boolean;
  onClose: () => void;
  code: string;
  pending: boolean;
  error: unknown;
  onSubmit: (body: Body) => void;
};

/** The buttons under every dialog form, and the server's answer when it is not about a field. */
function DialogFooter({
  pending,
  error,
  invalid,
  submit,
  submitting,
}: {
  pending: boolean;
  error: unknown;
  invalid: Invalid;
  submit: string;
  submitting: string;
}) {
  const t = useTranslations("admin");
  const errors = useTranslations("errors");
  // A field error already explains the refusal; INVALID_TRANSITION closes the dialog.
  const generic = error && !Object.keys(invalid).length ? error : null;
  return (
    <>
      {generic ? <Banner tone="danger">{errorMessage(errors, generic)}</Banner> : null}
      <div className="flex flex-wrap justify-end gap-3">
        <ModalClose asChild>
          <Button variant="outline">{t("close")}</Button>
        </ModalClose>
        <Button type="submit" disabled={pending} aria-busy={pending}>
          {pending ? submitting : submit}
        </Button>
      </div>
    </>
  );
}

/** Our text for the fields core refused, else what the form found itself. */
function problems(error: unknown, own: Invalid): Invalid {
  const fromServer = refusedAdminFields(error, SERVER_TEXTS);
  if (error instanceof ApiError && error.code === "PHONE_CHECK_REQUIRED") {
    fromServer.phone_call_checked = "phoneCheckRequired";
  }
  return Object.keys(fromServer).length ? fromServer : own;
}

function ConfirmDialog({ open, onClose, code, pending, error, onSubmit }: DialogProps<{ phone_call_checked: boolean }>) {
  const t = useTranslations("admin.confirmDialog");
  const v = useTranslations("admin.validation");
  const [checked, setChecked] = useState(false);
  const [own, setOwn] = useState<Invalid>({});
  const invalid = problems(error, own);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const result = check(phoneCheckSchema, { phone_call_checked: checked });
    setOwn((result.errors ?? {}) as Invalid);
    if (result.data) onSubmit(result.data);
  }
  return (
    <Modal
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
        setChecked(false);
        setOwn({});
      }}
      title={t("title", { code })}
      description={t("text")}
    >
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <Checkbox
          label={t("check")}
          checked={checked}
          onChange={(event) => setChecked(event.target.checked)}
          error={invalid.phone_call_checked ? v(invalid.phone_call_checked) : undefined}
        />
        <DialogFooter pending={pending} error={error} invalid={invalid} submit={t("submit")} submitting={t("submitting")} />
      </form>
    </Modal>
  );
}

function ShipDialog({ open, onClose, code, pending, error, onSubmit }: DialogProps<{ tracking_no?: string }>) {
  const t = useTranslations("admin.shipDialog");
  const v = useTranslations("admin.validation");
  const [tracking, setTracking] = useState("");
  const [own, setOwn] = useState<Invalid>({});
  const invalid = problems(error, own);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const result = check(shipSchema, { tracking_no: tracking });
    setOwn((result.errors ?? {}) as Invalid);
    if (result.data) onSubmit(result.data.tracking_no ? { tracking_no: result.data.tracking_no } : {});
  }
  return (
    <Modal
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
        setTracking("");
        setOwn({});
      }}
      title={t("title", { code })}
      description={t("text")}
    >
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <TextField
          label={t("tracking")}
          value={tracking}
          maxLength={TRACKING_MAX}
          autoComplete="off"
          onChange={(event) => setTracking(event.target.value)}
          error={invalid.tracking_no ? v(invalid.tracking_no) : undefined}
        />
        <DialogFooter pending={pending} error={error} invalid={invalid} submit={t("submit")} submitting={t("submitting")} />
      </form>
    </Modal>
  );
}

/** "Đã giao thành công" and "Đã hoàn hàng về kho": what the press will do, and one more press. */
function SureDialog({
  action,
  cod,
  open,
  onClose,
  code,
  pending,
  error,
  onSubmit,
}: DialogProps<Record<never, never>> & {
  action: "deliver" | "return";
  /** The courier collected the money: delivering also marks the payment as paid. */
  cod: boolean;
}) {
  const t = useTranslations(`admin.${action}Dialog`);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!pending) onSubmit({});
  }
  return (
    <Modal
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title={t("title", { code })}
      description={action === "deliver" && cod ? t("textCod") : t("text")}
    >
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <DialogFooter pending={pending} error={error} invalid={{}} submit={t("submit")} submitting={t("submitting")} />
      </form>
    </Modal>
  );
}

/** A labelled free text with its error; the shape of every reason box here. */
function ReasonField({
  id,
  label,
  value,
  onChange,
  error,
}: {
  id: string;
  label: ReactNode;
  value: string;
  onChange: (value: string) => void;
  error?: string;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-small font-medium">
        {label}
      </label>
      <textarea
        id={id}
        value={value}
        maxLength={REASON_MAX}
        rows={3}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        className="w-full border border-border bg-background px-3 py-2 text-body hover:border-muted aria-invalid:border-danger"
      />
      {error ? (
        <p id={`${id}-error`} className="text-caption text-danger">
          {error}
        </p>
      ) : null}
    </div>
  );
}

function FailDialog({ open, onClose, code, pending, error, onSubmit }: DialogProps<{ reason: string }>) {
  const t = useTranslations("admin.failDialog");
  const v = useTranslations("admin.validation");
  const id = useId();
  const [reason, setReason] = useState("");
  const [own, setOwn] = useState<Invalid>({});
  const invalid = problems(error, own);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const result = check(typedReasonSchema, { reason });
    setOwn((result.errors ?? {}) as Invalid);
    if (result.data) onSubmit(result.data);
  }
  return (
    <Modal
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
        setReason("");
        setOwn({});
      }}
      title={t("title")}
      description={t("text", { code })}
    >
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <ReasonField
          id={`${id}-reason`}
          label={t("reason")}
          value={reason}
          onChange={setReason}
          error={invalid.reason ? v(invalid.reason === "reasonRequired" ? "reasonEmpty" : invalid.reason) : undefined}
        />
        <DialogFooter pending={pending} error={error} invalid={invalid} submit={t("submit")} submitting={t("submitting")} />
      </form>
    </Modal>
  );
}

function CancelDialog({
  open,
  onClose,
  code,
  paid,
  pending,
  error,
  onSubmit,
}: DialogProps<{ reason: string }> & { paid: boolean }) {
  const t = useTranslations("admin.cancelDialog");
  const o = useTranslations("admin.order");
  const v = useTranslations("admin.validation");
  const id = useId();
  const [reason, setReason] = useState<CancelReason | null>(null);
  const [other, setOther] = useState("");
  const [own, setOwn] = useState<Invalid>({});
  const invalid = problems(error, own);
  const noteId = `${id}-note`;
  function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const text = reason === null ? "" : reason === "other" ? other : t(reason);
    const result = check(reasonSchema, { reason: text });
    setOwn((result.errors ?? {}) as Invalid);
    if (result.data) onSubmit(result.data);
  }
  return (
    <Modal
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
        setReason(null);
        setOther("");
        setOwn({});
      }}
      title={t("title")}
      description={t("text", { code })}
    >
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        {paid ? <Banner tone="info">{o("cancelPaid")}</Banner> : null}
        <fieldset
          className="flex flex-col gap-2"
          aria-invalid={invalid.reason ? true : undefined}
          aria-describedby={invalid.reason ? noteId : undefined}
        >
          <legend className="mb-2 text-small font-medium">{t("reasons")}</legend>
          <div className="flex flex-wrap gap-2">
            {CANCEL_REASONS.map((option) => (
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
            <ReasonField id={`${id}-other`} label={t("otherLabel")} value={other} onChange={setOther} />
          ) : null}
          {invalid.reason ? (
            <p id={noteId} className="text-caption text-danger">
              {v(invalid.reason)}
            </p>
          ) : null}
        </fieldset>
        <DialogFooter pending={pending} error={error} invalid={invalid} submit={t("submit")} submitting={t("submitting")} />
      </form>
    </Modal>
  );
}
