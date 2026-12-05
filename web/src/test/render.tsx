import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { StrictMode, type ReactNode } from "react";

import { AuthProvider } from "@/lib/auth/context";
import { CartProvider } from "@/lib/cart/context";
import { memoryGuestStorage, type GuestStorage } from "@/lib/cart/guest";
import { ChatProvider, type CustomerChatFactory } from "@/lib/chat/context";
import { createChat, type Chat } from "@/lib/chat/store";
import { createQueryClient } from "@/lib/query-client";

import en from "../../messages/en.json";
import vi_ from "../../messages/vi.json";
import { fakeUserAi, memoryStorage } from "./chat";
import type { fakeCore } from "./core";

/** A signed-in Customer's chat that answers from a script, never from the network. */
const scriptedCustomerChat: CustomerChatFactory = (_user, options) =>
  createChat(fakeUserAi(), memoryStorage(), options);

/** Renders like the app does, in StrictMode (effects run twice), against a fake core-api. */
export function renderApp(
  ui: ReactNode,
  core: ReturnType<typeof fakeCore>,
  locale: "vi" | "en" = "vi",
  /** The guest chat, when the test has one of its own. */
  chat?: Chat,
  /** The browser's cart; an empty one in memory otherwise. */
  guestCart: GuestStorage = memoryGuestStorage(),
  /** The chat of a signed-in Customer; a scripted one otherwise. */
  customerChat: CustomerChatFactory = scriptedCustomerChat,
) {
  const session = core.session();
  const auth = {
    session,
    coreApi: session.authorize(core.client),
    aiApi: session.authorize(core.aiClient),
  };
  const view = render(
    <StrictMode>
      <NextIntlClientProvider
        locale={locale}
        messages={locale === "vi" ? vi_ : en}
        timeZone="Asia/Ho_Chi_Minh"
      >
        <QueryClientProvider client={createQueryClient()}>
          <AuthProvider value={auth}>
            <CartProvider storage={guestCart} mergeOptions={{ lock: (task) => task() }}>
              <ChatProvider value={chat} customer={customerChat}>
                {ui}
              </ChatProvider>
            </CartProvider>
          </AuthProvider>
        </QueryClientProvider>
      </NextIntlClientProvider>
    </StrictMode>,
  );
  return { ...view, session };
}
