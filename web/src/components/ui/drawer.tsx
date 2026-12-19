"use client";

import { X } from "lucide-react";
import { useTranslations } from "next-intl";
import { Dialog } from "radix-ui";
import { useRef, type ReactNode } from "react";

import { useCloseOnBack } from "@/lib/use-close-on-back";
import { cn } from "@/lib/utils";

import { Button } from "./button";

type DrawerProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  /** Sits at the bottom, below the scrolling content. */
  footer?: ReactNode;
  /** A selector of what gets the focus first; the close button otherwise. */
  initialFocus?: string;
  /**
   * Runs once the drawer has closed. True: it moved the focus itself, e.g. by opening something
   * else, so the focus is not returned to the opener.
   */
  afterClose?: () => boolean;
  /** The edge it comes from. */
  side?: "left" | "right";
  children: ReactNode;
};

/** A panel from an edge, the left one by default. It traps the focus and gives it back. */
export function Drawer({
  open,
  onOpenChange,
  title,
  footer,
  initialFocus,
  afterClose,
  side = "left",
  children,
}: DrawerProps) {
  const t = useTranslations("drawer");
  const content = useRef<HTMLDivElement>(null);
  // Drawers are opened by buttons of their own, so the one to return to is remembered here.
  const opener = useRef<HTMLElement | null>(null);
  useCloseOnBack(() => open && onOpenChange(false));
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-30 bg-foreground/30" />
        <Dialog.Content
          ref={content}
          aria-describedby={undefined}
          onOpenAutoFocus={(event) => {
            opener.current = document.activeElement as HTMLElement | null;
            const target = initialFocus
              ? content.current?.querySelector<HTMLElement>(initialFocus)
              : null;
            if (!target) return;
            event.preventDefault();
            target.focus();
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            if (!afterClose?.()) opener.current?.focus();
          }}
          className={cn(
            "fixed inset-y-0 z-30 flex w-full max-w-110 flex-col bg-background shadow-float",
            side === "left" ? "left-0" : "right-0",
          )}
        >
          <div className="flex h-16 shrink-0 items-center justify-between gap-3 border-b border-border pr-2.5 pl-6">
            <Dialog.Title className="text-subtitle">{title}</Dialog.Title>
            <Dialog.Close asChild>
              <Button variant="ghost" size="icon" aria-label={t("close")}>
                <X aria-hidden className="size-5" />
              </Button>
            </Dialog.Close>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-6 py-4">
            {children}
          </div>
          {footer ? <div className="shrink-0 border-t border-border px-6 py-4">{footer}</div> : null}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
