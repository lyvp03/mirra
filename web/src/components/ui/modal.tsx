"use client";

import { X } from "lucide-react";
import { useTranslations } from "next-intl";
import { Dialog } from "radix-ui";
import { useRef, type ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * A centred dialog for a short form. Radix traps the focus inside, puts it on the first field and
 * gives it back to the opener; Escape and the overlay close it.
 */
export function Modal({
  open,
  onOpenChange,
  title,
  description,
  wide,
  above,
  closeButton,
  afterClose,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  /** For a long text, such as an FAQ answer. */
  wide?: boolean;
  /** Opened from inside the try-on box (z-40), so it must lie over it, overlay included. */
  above?: boolean;
  /** A cross in the corner, for a dialog with no button of its own to close it. */
  closeButton?: boolean;
  /**
   * Runs once the dialog has closed. True: it moved the focus itself, e.g. by opening something
   * else, so the focus is not returned to the opener.
   */
  afterClose?: () => boolean;
  children: ReactNode;
}) {
  const t = useTranslations("drawer");
  // Opened by buttons that are no Radix trigger, so the one to return to is remembered here.
  const opener = useRef<HTMLElement | null>(null);
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay
          className={cn("fixed inset-0 bg-foreground/30", above ? "z-50" : "z-30")}
        />
        <Dialog.Content
          // Radix names the description itself; without one it must be told so.
          {...(description ? {} : { "aria-describedby": undefined })}
          onOpenAutoFocus={() => {
            opener.current = document.activeElement as HTMLElement | null;
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            if (!afterClose?.()) opener.current?.focus();
          }}
          className={cn(
            "fixed top-1/2 left-1/2 flex max-h-[calc(100vh-2rem)] w-[calc(100%-2rem)] -translate-1/2 flex-col gap-4 overflow-y-auto bg-background p-6 shadow-float",
            wide ? "max-w-160" : "max-w-110",
            above ? "z-50" : "z-30",
          )}
        >
          <Dialog.Title className={cn("text-subtitle", closeButton && "pr-10")}>{title}</Dialog.Title>
          {closeButton ? (
            <Dialog.Close
              aria-label={t("close")}
              className="absolute top-1.5 right-1.5 grid size-control place-items-center"
            >
              <X aria-hidden className="size-5" />
            </Dialog.Close>
          ) : null}
          {description ? (
            <Dialog.Description className="text-small text-muted">{description}</Dialog.Description>
          ) : null}
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export const ModalClose = Dialog.Close;
