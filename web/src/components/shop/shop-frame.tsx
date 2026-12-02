import type { ReactNode } from "react";

import { BesideChat } from "@/components/chat/beside-chat";
import { ChatWidget } from "@/components/chat/chat-widget";
import type { Category } from "@/lib/catalog/schemas";
import { UNKNOWN_SETTINGS, type ShopSettings } from "@/lib/catalog/settings";

import { Footer } from "./footer";
import { Header } from "./header";
import { PromoBar } from "./promo-bar";
import { VerifyEmailBanner } from "./verify-email-banner";

/**
 * The frame around every shop and account screen. Without the catalog data (core-api could not
 * be reached) the menu holds what needs no categories.
 */
export function ShopFrame({
  categories = [],
  settings = UNKNOWN_SETTINGS,
  children,
}: {
  categories?: Category[];
  settings?: ShopSettings;
  children: ReactNode;
}) {
  return (
    <div className="flex min-h-dvh flex-col">
      <BesideChat>
        <PromoBar settings={settings} />
        <Header
          categories={categories}
          showTryOn={settings.tryOnEnabled}
          freeRules={settings.freeRules}
        />
        <VerifyEmailBanner />
        <main className="container-page flex-1">{children}</main>
        <Footer />
      </BesideChat>
      <ChatWidget />
    </div>
  );
}
