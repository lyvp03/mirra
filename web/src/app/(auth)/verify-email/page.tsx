import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { VerifyEmailPanel } from "./verify-email-panel";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("verifyEmail");
  return { title: `${t("metaTitle")} · Mirra` };
}

// Screen S13, states 2 and 3; e-mails link here with `?token=`.
export default async function VerifyEmailPage({ searchParams }: PageProps<"/verify-email">) {
  const { token } = await searchParams;
  return <VerifyEmailPanel token={typeof token === "string" ? token : ""} />;
}
