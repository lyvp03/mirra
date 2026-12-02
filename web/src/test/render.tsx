import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { StrictMode, type ReactNode } from "react";

import { AuthProvider } from "@/lib/auth/context";
import { ChatProvider } from "@/lib/chat/context";
import type { Chat } from "@/lib/chat/store";
import { createQueryClient } from "@/lib/query-client";

import en from "../../messages/en.json";
import vi_ from "../../messages/vi.json";
import type { fakeCore } from "./core";

/** Renders like the app does, in StrictMode (effects run twice), against a fake core-api. */
export function renderApp(
  ui: ReactNode,
  core: ReturnType<typeof fakeCore>,
  locale: "vi" | "en" = "vi",
  /** The guest chat, when the test has one of its own. */
  chat?: Chat,
) {
  const session = core.session();
  const auth = { session, coreApi: session.authorize(core.client) };
  const view = render(
    <StrictMode>
      <NextIntlClientProvider
        locale={locale}
        messages={locale === "vi" ? vi_ : en}
        timeZone="Asia/Ho_Chi_Minh"
      >
        <QueryClientProvider client={createQueryClient()}>
          <AuthProvider value={auth}>
            <ChatProvider value={chat}>{ui}</ChatProvider>
          </AuthProvider>
        </QueryClientProvider>
      </NextIntlClientProvider>
    </StrictMode>,
  );
  return { ...view, session };
}
