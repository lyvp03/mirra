"use client";

// S20 (UC12.1, B9 F5; plan C10 section 4): the customer agrees to the processing of her photos
// before anything is uploaded. The text is the one of the version in force; a version the web
// has no text for cannot be accepted (ADR 0029 D1).
import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Modal } from "@/components/ui/modal";
import { errorMessage } from "@/lib/api";
import { useTryOnApi } from "@/lib/tryon/api";
import { hasTerms, TERMS, termsValues } from "@/lib/tryon/consent";
import { useTryOn } from "@/lib/tryon/context";
import { DEFAULT_TRYON_SETTINGS } from "@/lib/catalog/settings";

export function ConsentDialog({
  version,
  onAccepted,
  onDismiss,
}: {
  /** The version ai-service says is in force. */
  version: string;
  onAccepted: () => void;
  /** "Để sau", Escape or the overlay: nothing is uploaded. */
  onDismiss: () => void;
}) {
  const t = useTranslations("tryon.consent");
  const terms = useTranslations("tryon.terms");
  const errors = useTranslations("errors");
  const api = useTryOnApi();
  const settings = useTryOn()?.settings ?? DEFAULT_TRYON_SETTINGS;
  const [checked, setChecked] = useState(false);
  const [missing, setMissing] = useState(false);
  const accept = useMutation({
    mutationFn: () => api.acceptConsent(version),
    onSuccess: onAccepted,
  });
  const known = hasTerms(version);
  const values = termsValues(settings);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!known || accept.isPending) return;
    if (!checked) {
      setMissing(true);
      return;
    }
    accept.mutate();
  }

  return (
    <Modal
      open
      above
      onOpenChange={(open) => !open && !accept.isPending && onDismiss()}
      title={t("title")}
      wide
      description={known ? terms(`${version}.intro`, values) : undefined}
    >
      {known ? (
        <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
          <ul className="flex list-disc flex-col gap-2 pl-5 text-small">
            {TERMS[version].map((point) => (
              <li key={point}>{terms(`${version}.${point}`, values)}</li>
            ))}
          </ul>
          <p className="text-caption text-muted">{t("version", { version })}</p>
          <Checkbox
            label={t("check")}
            checked={checked}
            onChange={(event) => {
              setChecked(event.target.checked);
              setMissing(false);
            }}
            error={missing ? t("required") : undefined}
          />
          {accept.error ? (
            <Banner tone="danger">{errorMessage(errors, accept.error)}</Banner>
          ) : null}
          <div className="flex flex-wrap justify-end gap-3">
            <Button variant="outline" disabled={accept.isPending} onClick={onDismiss}>
              {t("later")}
            </Button>
            <Button type="submit" disabled={accept.isPending} aria-busy={accept.isPending}>
              {accept.isPending ? t("accepting") : t("accept")}
            </Button>
          </div>
        </form>
      ) : (
        <>
          <Banner tone="info">{t("unknown")}</Banner>
          <div className="flex justify-end">
            <Button variant="outline" onClick={onDismiss}>
              {t("later")}
            </Button>
          </div>
        </>
      )}
    </Modal>
  );
}
