"use client";

import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect } from "react";

import { Banner } from "@/components/ui/banner";
import { setShopNotice, useShopNotice } from "@/lib/shop-notice";

/** Why the user is on the home page and not where they were going; gone on the next page. */
export function ShopNotice() {
  const t = useTranslations("shop.notice");
  const notice = useShopNotice();
  const home = usePathname() === "/";
  useEffect(() => {
    if (!home) setShopNotice(null);
  }, [home]);
  if (!notice || !home) return null;
  return (
    <div className="container-page pt-4">
      <Banner tone="info">{t(notice)}</Banner>
    </div>
  );
}
