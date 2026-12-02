import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { safeNext } from "@/lib/auth/next";

import { LoginForm } from "./login-form";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("login");
  return { title: `${t("title")} · Mirra` };
}

// Screen S11. `?next=` is the page to come back to, a path of this site only.
export default async function LoginPage({ searchParams }: PageProps<"/login">) {
  const { next } = await searchParams;
  return <LoginForm next={safeNext(next)} />;
}
