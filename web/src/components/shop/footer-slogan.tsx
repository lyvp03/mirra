"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

/** The slogan is a home page line: no other page (login, cart, checkout) carries it. */
export function FooterSlogan({ children }: { children: ReactNode }) {
  if (usePathname() !== "/") return null;
  return (
    <div className="container-page pt-12 pb-2">
      <p className="max-w-180 text-title-mobile font-medium md:text-title">{children}</p>
    </div>
  );
}
