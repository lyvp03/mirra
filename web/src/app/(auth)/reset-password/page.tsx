import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PasswordResetForm } from "./password-reset-form";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("resetPassword");
  return { title: `${t("metaTitle")} · Mirra` };
}

// Screen S14: without a token it asks for the e-mail; the link in that e-mail adds `?token=`.
export default async function ResetPasswordPage({ searchParams }: PageProps<"/reset-password">) {
  const { token } = await searchParams;
  const link = typeof token === "string" ? token : "";
  // The key gives each step its own state.
  return <PasswordResetForm key={link} token={link} />;
}
