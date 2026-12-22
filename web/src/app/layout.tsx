import type { Metadata } from "next";
import { Cormorant_Garamond, Dancing_Script, Great_Vibes, Plus_Jakarta_Sans } from "next/font/google";
import { NextIntlClientProvider } from "next-intl";
import { getLocale, getTranslations } from "next-intl/server";

import { Providers } from "./providers";
import "./globals.css";

const jakarta = Plus_Jakarta_Sans({
  subsets: ["latin", "vietnamese"],
  variable: "--font-jakarta",
});
const dancing = Dancing_Script({
  subsets: ["latin", "vietnamese"],
  variable: "--font-dancing",
});
// The home hero's calligraphy and its spaced serif capitals (ADR 0044).
const vibes = Great_Vibes({
  subsets: ["latin", "vietnamese"],
  weight: "400",
  variable: "--font-vibes",
});
const cormorant = Cormorant_Garamond({
  subsets: ["latin", "vietnamese"],
  weight: "600",
  variable: "--font-cormorant",
});

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("shop");
  return { title: "Mirra", description: t("tagline") };
}

export default async function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang={await getLocale()} className={`${jakarta.variable} ${dancing.variable} ${vibes.variable} ${cormorant.variable}`}>
      <body>
        <NextIntlClientProvider>
          <Providers>{children}</Providers>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
