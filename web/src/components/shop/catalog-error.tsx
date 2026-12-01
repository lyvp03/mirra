"use client";

import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useTransition } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";

import { CatalogLink } from "./catalog-link";

/** The catalog could not be read: why, and a way to ask again. */
export function CatalogError({ code, onRetry }: { code: string; onRetry?: () => void }) {
  const t = useTranslations("catalog");
  const errors = useTranslations("errors");
  const list = useTranslations("list.empty");
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  return (
    <div className="py-16 text-center">
      <h1 className="text-title-mobile md:text-title">{t("errorTitle")}</h1>
      <p role="alert" className="mt-3 text-muted">
        {errorMessage(errors, new ApiError(code, 0))}
      </p>
      <div className="mt-8 flex flex-wrap justify-center gap-2">
        {code === "VALIDATION_ERROR" ? (
          // Asking again for the same address would be refused again.
          <Button asChild>
            <CatalogLink href="/products">{list("viewAll")}</CatalogLink>
          </Button>
        ) : (
          <Button
            disabled={pending}
            // `refresh` renders the page on the server again.
            onClick={() => startTransition(onRetry ?? (() => router.refresh()))}
          >
            {t("retry")}
          </Button>
        )}
      </div>
    </div>
  );
}
