import type { ReactNode } from "react";

import { Footer } from "./footer";
import { Header } from "./header";
import { PromoBar } from "./promo-bar";
import { VerifyEmailBanner } from "./verify-email-banner";

/** The frame around every shop and account screen. */
export function ShopFrame({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <PromoBar />
      <Header />
      <VerifyEmailBanner />
      <main className="container-page flex-1">{children}</main>
      <Footer />
    </div>
  );
}
