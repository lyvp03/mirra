import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ProfileScreen } from "@/components/account/profile-screen";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("profile");
  return { title: `${t("title")} · Mirra` };
}

// Screen S15.
export default function ProfilePage() {
  return <ProfileScreen />;
}
