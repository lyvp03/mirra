"use client";

import type { ReactNode } from "react";

import { useChatAvailable, useChatState } from "@/lib/chat/context";

/**
 * The page under the chat. From 1280 px the open chat (440 px) stands beside the page, which
 * makes room for it instead of being covered; the frame is the container its `page-xl` layout
 * is measured on (globals.css), so the header and the grids fit the width that is left.
 */
export function BesideChat({ children }: { children: ReactNode }) {
  const available = useChatAvailable();
  const { open } = useChatState();
  return (
    <div
      data-chat={available && open ? "open" : undefined}
      className="@container/page flex flex-1 flex-col xl:data-[chat=open]:pr-110"
    >
      {children}
      {/* On a phone the end of every page can be scrolled clear of the chat button. */}
      {available ? <div aria-hidden data-chat-room className="h-16 md:hidden" /> : null}
    </div>
  );
}
