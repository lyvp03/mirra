"use client";

import { createContext, useContext, useEffect, useSyncExternalStore, type ReactNode } from "react";

import { guestAiApi } from "@/lib/api";
import { useSession } from "@/lib/auth/context";

import { createChatApi } from "./api";
import { browserStorage } from "./storage";
import { CLOSED_CHAT, createChat, type Chat, type ChatState } from "./store";

/** The chat of this browser tab; replaced in tests. */
const chat = createChat(createChatApi(guestAiApi), browserStorage);

const ChatContext = createContext<Chat>(chat);

export function ChatProvider({ value, children }: { value?: Chat; children: ReactNode }) {
  const inherited = useContext(ChatContext);
  const current = value ?? inherited;
  const { status } = useSession();
  // The guest's conversation is not the account's, and nobody who uses the browser after a
  // sign-out should find it.
  useEffect(() => {
    if (status === "signedIn") current.forget();
  }, [current, status]);
  return <ChatContext value={current}>{children}</ChatContext>;
}

export function useChat(): Chat {
  return useContext(ChatContext);
}

export function useChatState(): ChatState {
  const chat = useChat();
  return useSyncExternalStore(chat.subscribe, chat.getState, () => CLOSED_CHAT);
}

/**
 * Whether the visitor sees the chat: guests only until signed-in chat arrives with the
 * confirmation card (plan C3, D3). Not while the session is still being restored.
 */
export function useChatAvailable(): boolean {
  return useSession().status === "guest";
}
