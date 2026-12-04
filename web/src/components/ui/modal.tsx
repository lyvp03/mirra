"use client";

import { Dialog } from "radix-ui";
import type { ReactNode } from "react";

/**
 * A centred dialog for a short form. Radix traps the focus inside, puts it on the first field and
 * gives it back to the opener; Escape and the overlay close it.
 */
export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-30 bg-foreground/30" />
        <Dialog.Content
          aria-describedby={description ? undefined : undefined}
          className="fixed top-1/2 left-1/2 z-30 flex w-[calc(100%-2rem)] max-w-110 -translate-1/2 flex-col gap-4 bg-background p-6 shadow-float"
        >
          <Dialog.Title className="text-subtitle">{title}</Dialog.Title>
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
