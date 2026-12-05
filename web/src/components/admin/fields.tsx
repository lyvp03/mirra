"use client";

import { useTranslations } from "next-intl";
import { useId, type ComponentProps, type ReactNode } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Modal, ModalClose } from "@/components/ui/modal";
import { errorMessage } from "@/lib/api";
import { cn } from "@/lib/utils";

const CONTROL = "w-full border border-border bg-background px-3 text-body hover:border-muted aria-invalid:border-danger";

/** A labelled `<select>` with its note or error, like `TextField`. */
export function SelectField({
  label,
  error,
  help,
  aside,
  className,
  children,
  ...props
}: ComponentProps<"select"> & { label: ReactNode; error?: ReactNode; help?: ReactNode; aside?: ReactNode }) {
  const id = useId();
  const note = error ?? help;
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-small font-medium">
          {label}
        </label>
        {aside}
      </div>
      <select
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={note ? `${id}-note` : undefined}
        className={cn(CONTROL, "h-11", className)}
        {...props}
      >
        {children}
      </select>
      {note ? (
        <p id={`${id}-note`} className={cn("text-caption", error ? "text-danger" : "text-muted")}>
          {note}
        </p>
      ) : null}
    </div>
  );
}

/** A labelled `<textarea>` with its note or error. */
export function TextAreaField({
  label,
  error,
  help,
  aside,
  className,
  ...props
}: ComponentProps<"textarea"> & { label: ReactNode; error?: ReactNode; help?: ReactNode; aside?: ReactNode }) {
  const id = useId();
  const note = error ?? help;
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-small font-medium">
          {label}
        </label>
        {aside}
      </div>
      <textarea
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={note ? `${id}-note` : undefined}
        className={cn(CONTROL, "py-2", className)}
        {...props}
      />
      {note ? (
        <p id={`${id}-note`} className={cn("text-caption", error ? "text-danger" : "text-muted")}>
          {note}
        </p>
      ) : null}
    </div>
  );
}

/** A section of an editor: a heading, an optional line under it, and its content. */
export function EditorSection({
  id,
  title,
  text,
  children,
}: {
  id: string;
  title: string;
  text?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={`${id}-title`} id={id} className="flex flex-col gap-4 border border-border p-6">
      <div className="flex flex-col gap-1">
        <h2 id={`${id}-title`} className="text-subtitle">
          {title}
        </h2>
        {text ? <p className="text-small text-muted">{text}</p> : null}
      </div>
      {children}
    </section>
  );
}

/** "Delete …?" with the refusal by its code; the caller closes it once done. */
export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirm,
  pending,
  error,
  errorText,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: ReactNode;
  confirm: string;
  pending: boolean;
  error: unknown;
  /** The refusal's text when it says more than its code (e.g. the colours concerned). */
  errorText?: string | null;
  onConfirm: () => void;
}) {
  const t = useTranslations("admin");
  const errors = useTranslations("errors");
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={title} description={description}>
      {error ? <Banner tone="danger">{errorText ?? errorMessage(errors, error)}</Banner> : null}
      <div className="flex flex-wrap justify-end gap-3">
        <ModalClose asChild>
          <Button variant="outline">{t("close")}</Button>
        </ModalClose>
        <Button disabled={pending} aria-busy={pending} onClick={onConfirm}>
          {confirm}
        </Button>
      </div>
    </Modal>
  );
}
