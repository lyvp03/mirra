import type { ReactNode } from "react";

import { BesideChat } from "@/components/chat/beside-chat";
import { ChatWidget } from "@/components/chat/chat-widget";
import type { Category } from "@/lib/catalog/schemas";
import { UNKNOWN_SETTINGS, type ShopSettings } from "@/lib/catalog/settings";
import { TryOnProvider } from "@/lib/tryon/context";

import { Footer } from "./footer";
import { Header } from "./header";
import { PromoBar } from "./promo-bar";
import { ShopNotice } from "./shop-notice";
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
  // The webcam box asks a shopper to stand back for a garment worn below the waist.
  const slots = Object.fromEntries(categories.map((category) => [category.slug, category.slot]));
  return (
    // The try-on box opens over any shop page: the product page, the chat cards, S23 (C10).
    <TryOnProvider settings={settings} slots={slots}>
      <div className="flex min-h-dvh flex-col">
        <BesideChat>
          <PromoBar settings={settings} />
          <Header
            categories={categories}
            showTryOn={settings.tryOnEnabled}
            freeRules={settings.freeRules}
          />
          <VerifyEmailBanner />
          <ShopNotice />
          <main className="container-page flex-1">{children}</main>
          <Footer />
        </BesideChat>
        <ChatWidget support={settings.support} />
      </div>
    </TryOnProvider>
  );
}
