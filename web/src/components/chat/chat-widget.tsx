"use client";

import { Sparkles } from "lucide-react";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { Dialog } from "radix-ui";
import { useEffect, useRef } from "react";

import type { SupportChannels } from "@/lib/catalog/settings";
import { useChat, useChatAvailable, useChatState } from "@/lib/chat/context";
import { productOfPath } from "@/lib/chat/links";
import { cn } from "@/lib/utils";
import { useCloseOnBack } from "@/lib/use-close-on-back";
import { useKeepClear } from "@/lib/use-keep-clear";
import { useRoomyScreen, useWideScreen } from "@/lib/use-wide-screen";

import { ChatPanel } from "./chat-panel";

/**
 * The floating button of Mirra AI and the chat it opens (S24): for guests and signed-in
 * Customers; Staff and Admin get theirs in C7.
 */
export function ChatWidget({
  support = null,
}: {
  /** The shop's contact channels, for "Liên hệ nhân viên" (ADR 0046); `null`: unknown. */
  support?: SupportChannels | null;
}) {
  return useChatAvailable() ? <ChatDialog support={support} /> : null;
}

/**
 * From 1280 px the chat stands beside the page, which makes room for it and stays usable
 * (BesideChat). Narrower, it covers the page: a modal sheet over the dimmed page from the
 * desktop width, the whole screen on a phone; it leaves when a link leads elsewhere.
 */
function ChatDialog({ support }: { support: SupportChannels | null }) {
  const t = useTranslations("chat");
  const chat = useChat();
  const { open, status } = useChatState();
  const pathname = usePathname();
  const page = productOfPath(pathname);
  const wide = useWideScreen();
  const beside = useRoomyScreen() && wide;
  const launcher = useRef<HTMLButtonElement>(null);
  const content = useRef<HTMLDivElement>(null);
  // On a phone, where the page scrolls under it, the button steps aside while it would cover a
  // link or a field. Wider, it keeps its corner (mockups S01, S04): a product page's column of
  // controls stays in place (sticky), and a button that gave way to it would be gone.
  const covering = useKeepClear(launcher, `${pathname} ${open}`, !wide);
  const leave = () => {
    if (!beside) chat.close();
  };
  useCloseOnBack(() => open && leave());
  useEffect(() => chat.visit(page), [chat, page, open, status]);

  return (
    <Dialog.Root open={open} onOpenChange={(next) => !next && chat.close()} modal={!beside}>
      <button
        ref={launcher}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => chat.open(page)}
        data-covering={covering || undefined}
        className={cn(
          // Above a bar fixed to the bottom of a phone, if there is one (`useBottomBar`).
          "fixed right-4 bottom-[calc(var(--bottom-bar,0px)+1rem)] z-20 inline-flex h-12 min-w-12 items-center justify-center gap-2 rounded-full bg-foreground text-small font-medium text-white shadow-float md:right-6 md:bottom-6 md:pr-4 md:pl-3",
          // Below the edge of the screen, back as soon as the keyboard reaches it.
          "transition-[translate,opacity] duration-200 motion-reduce:transition-none data-covering:not-focus-visible:translate-y-[calc(100%+2rem+var(--bottom-bar,0px))] data-covering:not-focus-visible:opacity-0",
        )}
      >
        <Sparkles aria-hidden className="size-5 text-ai" />
        <span className="max-md:sr-only">{t("launch")}</span>
      </button>
      <Dialog.Portal>
        {beside ? null : <Dialog.Overlay className="fixed inset-0 z-30 bg-foreground/30" />}
        <Dialog.Content
          ref={content}
          onOpenAutoFocus={(event) => {
            // On a phone the keyboard would cover half the chat before anything is read.
            const input = content.current?.querySelector<HTMLElement>("[data-chat-input]");
            if (!wide || !input) return;
            event.preventDefault();
            input.focus();
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            launcher.current?.focus();
          }}
          // Beside the page, working with the page does not dismiss the chat; over it, a press
          // on the dimmed page does.
          onInteractOutside={(event) => {
            if (beside) event.preventDefault();
          }}
          className="fixed inset-y-0 right-0 z-30 flex w-full flex-col bg-background shadow-float md:max-w-110"
        >
          <ChatPanel page={page} onLeave={leave} support={support} />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
