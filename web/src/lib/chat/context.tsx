"use client";

import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import { aiApi, guestAiApi } from "@/lib/api";
import { ADMIN_KEY } from "@/lib/admin/api";
import { useSession } from "@/lib/auth/context";
import type { User } from "@/lib/auth/schemas";
import { CART_KEY } from "@/lib/cart/context";

import { createChatApi, createUserChatApi } from "./api";
import { accountStorage, browserStorage } from "./storage";
import { CLOSED_CHAT, createChat, type Chat, type ChatOptions, type ChatState } from "./store";

/** The guest chat of this browser tab. */
const guestChat = createChat(createChatApi(guestAiApi), browserStorage);

/** The chat of a signed-in account (Customer, Staff or Admin), kept under keys of the account. */
export type CustomerChatFactory = (user: User, options: ChatOptions) => Chat;

const customerChat: CustomerChatFactory = (user, options) =>
  createChat(createUserChatApi(aiApi, user.id), accountStorage(user.id), options);

/** `null`: nobody to chat with yet (the session is being restored). */
const ChatContext = createContext<Chat | null>(null);
const GuestContext = createContext<Chat>(guestChat);

export function ChatProvider({
  value,
  customer = customerChat,
  children,
}: {
  /** The guest chat; replaced in tests. */
  value?: Chat;
  customer?: CustomerChatFactory;
  children: ReactNode;
}) {
  const inherited = useContext(GuestContext);
  const guest = value ?? inherited;
  const { status, user } = useSession();
  const queryClient = useQueryClient();
  const account = status === "signedIn" ? user : null;

  // One chat per account and tab. A confirmed `add_to_cart` makes the cart stale; a confirmed
  // `update_order_status` the back office's orders and stock (ADR 0042).
  const signedIn = useMemo(
    () =>
      account
        ? customer(account, {
            onActionResult: (tool) =>
              void queryClient.invalidateQueries({
                queryKey: tool === "update_order_status" ? ADMIN_KEY : CART_KEY,
              }),
          })
        : null,
    // Only another account is another chat; a new copy of the same user is not.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [account?.id, customer, queryClient],
  );

  // The guest's conversation is not the account's, and nobody who uses the browser after a
  // sign-out should find it.
  useEffect(() => {
    if (status === "signedIn") guest.forget();
  }, [guest, status]);

  // Signed out, or another account: the account's chat leaves the tab and the browser.
  const previous = useRef<Chat | null>(null);
  useEffect(() => {
    if (previous.current && previous.current !== signedIn) previous.current.forget();
    previous.current = signedIn;
  }, [signedIn]);

  const active = status === "guest" ? guest : signedIn;
  return (
    <GuestContext value={guest}>
      <ChatContext value={active}>{children}</ChatContext>
    </GuestContext>
  );
}

/** The chat of whoever uses the shop; the guest's when there is none, so hooks stay simple. */
export function useChat(): Chat {
  const active = useContext(ChatContext);
  const guest = useContext(GuestContext);
  return active ?? guest;
}

export function useChatState(): ChatState {
  const chat = useChat();
  return useSyncExternalStore(chat.subscribe, chat.getState, () => CLOSED_CHAT);
}

/**
 * Whether the shop shows its chat: guests and signed-in Customers (plan C4). Not while the
 * session is still being restored. Staff and Admin chat on their own screen (ADR 0042).
 */
export function useChatAvailable(): boolean {
  const active = useContext(ChatContext) !== null;
  const { user } = useSession(); // every render calls both hooks, in this order
  return active && !isStaffUser(user);
}

/** Whether the back office's assistant screen can chat: a signed-in Staff or Admin (ADR 0042). */
export function useStaffChatAvailable(): boolean {
  const active = useContext(ChatContext) !== null;
  const { user } = useSession();
  return active && isStaffUser(user);
}

const isStaffUser = (user: User | null | undefined) =>
  user?.role === "STAFF" || user?.role === "ADMIN";
