import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AddressBook } from "@/components/account/address-book";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("addresses");
  return { title: `${t("title")} · Mirra` };
}

// Screen S16.
export default function AddressesPage() {
  return <AddressBook />;
}
