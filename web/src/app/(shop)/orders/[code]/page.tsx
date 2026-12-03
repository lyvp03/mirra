import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { GuestTracking } from "@/components/orders/guest-tracking";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("orders.track");
  return { title: `${t("title")} · Mirra` };
}

// Screen S10: the guest's order behind the e-mail link `/orders/{code}?token=…` (B5 2-3). The
// token is read here once and kept in the browser, which takes it out of the address.
export default async function GuestOrderPage({
  params,
  searchParams,
}: PageProps<"/orders/[code]">) {
  const { code } = await params;
  const { token } = await searchParams;
  return (
    <GuestTracking code={code} tokenFromUrl={typeof token === "string" && token ? token : null} />
  );
}
