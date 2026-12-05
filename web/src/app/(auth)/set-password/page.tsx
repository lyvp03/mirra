import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { SetPasswordForm } from "./set-password-form";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("setPassword");
  return { title: `${t("metaTitle")} · Mirra`, robots: { index: false } };
}

// The link of the staff invitation (UC25.1; plan C9 section 5): `?token=` of a SET_PASSWORD
// link, valid 24 h and once.
export default async function SetPasswordPage({ searchParams }: PageProps<"/set-password">) {
  const { token } = await searchParams;
  const link = typeof token === "string" ? token : "";
  return <SetPasswordForm key={link} token={link} />;
}
