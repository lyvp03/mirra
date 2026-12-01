import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { RegisterForm } from "./register-form";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("register");
  return { title: `${t("title")} · Mirra` };
}

// Screen S12, and state 1 of S13 once the account exists.
export default function RegisterPage() {
  return <RegisterForm />;
}
