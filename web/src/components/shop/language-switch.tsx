"use client";

import { useLocale, useTranslations } from "next-intl";
import { useTransition } from "react";

import { Button } from "@/components/ui/button";
import { setLocale } from "@/i18n/actions";
import { LOCALES } from "@/i18n/config";

export function LanguageSwitch() {
  const t = useTranslations("language");
  const current = useLocale();
  const [pending, startTransition] = useTransition();
  return (
    <div role="group" aria-label={t("label")} className="flex">
      {LOCALES.map((locale) => (
        <Button
          key={locale}
          variant={locale === current ? "default" : "ghost"}
          size="sm"
          lang={locale}
          aria-label={t(locale)}
          aria-pressed={locale === current}
          disabled={pending}
          onClick={() => startTransition(() => setLocale(locale))}
        >
          {locale.toUpperCase()}
        </Button>
      ))}
    </div>
  );
}
