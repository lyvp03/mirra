"use client";

import { Dialog } from "radix-ui";
import type { ReactNode } from "react";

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
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  /** For a long text, such as an FAQ answer. */
  wide?: boolean;
  children: ReactNode;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-30 bg-foreground/30" />
        <Dialog.Content
          aria-describedby={description ? undefined : undefined}
          className={cn(
            "fixed top-1/2 left-1/2 z-30 flex max-h-[calc(100vh-2rem)] w-[calc(100%-2rem)] -translate-1/2 flex-col gap-4 overflow-y-auto bg-background p-6 shadow-float",
            wide ? "max-w-160" : "max-w-110",
          )}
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
