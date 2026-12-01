import Link from "next/link";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";

// Screen S26.
export default function NotFound() {
  const t = useTranslations("notFound");
  return (
    <main className="container-page py-16 text-center">
      <h1 className="text-title-mobile md:text-title">{t("title")}</h1>
      <p className="mt-3 text-muted">{t("text")}</p>
      <Button asChild className="mt-8">
        <Link href="/">{t("home")}</Link>
      </Button>
    </main>
  );
}
