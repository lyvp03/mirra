import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PaymentScreen } from "@/components/payment/payment-screen";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("payment");
  return { title: `${t("title")} · Mirra` };
}

// Screen S08: the VietQR payment of an order. payOS sends the buyer back here with `?from=payos`
// (ADR 0026 D5); the payment itself is read in the browser, with the session or the guest's token.
export default async function PaymentPage({
  params,
  searchParams,
}: PageProps<"/checkout/payment/[code]">) {
  const { code } = await params;
  const { from } = await searchParams;
  return <PaymentScreen code={code} fromPayos={from === "payos"} />;
}
