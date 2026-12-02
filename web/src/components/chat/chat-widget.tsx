"use client";

import { Sparkles } from "lucide-react";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { Dialog } from "radix-ui";
import { useEffect, useRef } from "react";

import { useChat, useChatAvailable, useChatState } from "@/lib/chat/context";
import { productOfPath } from "@/lib/chat/links";
import { useCloseOnBack } from "@/lib/use-close-on-back";
import { useWideScreen } from "@/lib/use-wide-screen";

import { ChatPanel } from "./chat-panel";

/** The floating button of Mirra AI and the chat it opens (S24); for guests only until C4. */
export function ChatWidget() {
  return useChatAvailable() ? <GuestChat /> : null;
}

/**
 * From the desktop width the chat stands beside the page, which stays usable. On a phone it
 * covers the screen, so it is modal and leaves when a link leads elsewhere.
 */
function GuestChat() {
  const t = useTranslations("chat");
  const chat = useChat();
  const { open, status } = useChatState();
  const page = productOfPath(usePathname());
  const wide = useWideScreen();
  const launcher = useRef<HTMLButtonElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const leave = () => {
    if (!wide) chat.close();
  };
  useCloseOnBack(() => open && leave());
  useEffect(() => chat.visit(page), [chat, page, open, status]);

  return (
    <Dialog.Root open={open} onOpenChange={(next) => !next && chat.close()} modal={!wide}>
      <button
        ref={launcher}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => chat.open(page)}
        className="fixed right-4 bottom-4 z-20 inline-flex h-12 min-w-12 items-center justify-center gap-2 rounded-full bg-foreground text-small font-medium text-white shadow-float md:right-6 md:bottom-6 md:pr-4 md:pl-3"
      >
        <Sparkles aria-hidden className="size-5 text-ai" />
        <span className="max-md:sr-only">{t("launch")}</span>
      </button>
      <Dialog.Portal>
        {wide ? null : <Dialog.Overlay className="fixed inset-0 z-30 bg-foreground/30" />}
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
          // Beside the page, working with the page does not dismiss the chat.
          onInteractOutside={(event) => event.preventDefault()}
          className="fixed inset-y-0 right-0 z-30 flex w-full flex-col bg-background shadow-float md:max-w-110"
        >
          <ChatPanel page={page} onLeave={leave} />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
