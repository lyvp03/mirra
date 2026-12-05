"use client";

// The try-on box (S21, S22; plan C10 rules 1 and 4): a dialog over the page that asked for it,
// the whole screen at 390 px. It opens behind the consent (S20); a later `CONSENT_REQUIRED`
// (the terms changed meanwhile) shows S20 again and retries the refused call once.
import { useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useTranslations } from "next-intl";
import { Dialog } from "radix-ui";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { useTryOn, type TryOnMode, type TryOnRequest } from "@/lib/tryon/context";
import { tryOnKey, useConsent } from "@/lib/tryon/queries";
import type { Consent } from "@/lib/tryon/schemas";

import { ConsentDialog } from "./consent-dialog";
import { PhotoTryOn } from "./photo-tryon";
import { ConsentContext, PAUSING_CODES, type RequireConsent } from "./refusal";
import { WebcamView } from "./webcam-view";

export function TryOnDialog({
  request,
  onClose,
  onMode,
}: {
  request: TryOnRequest;
  onClose: () => void;
  /** Switches between the photo and the webcam try-on (refused camera, "Thử bằng ảnh"). */
  onMode: (mode: TryOnMode) => void;
}) {
  const t = useTranslations("tryon.box");
  const title = request.mode === "webcam" ? t("webcamTitle") : t("photoTitle");
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-foreground/30" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed inset-0 z-40 flex flex-col bg-background md:inset-auto md:top-1/2 md:left-1/2 md:max-h-[calc(100dvh-4rem)] md:w-[min(60rem,calc(100%-4rem))] md:-translate-1/2 md:shadow-float"
        >
          <header className="flex shrink-0 items-center justify-between gap-3 border-b border-border px-4 py-3">
            <Dialog.Title className="text-subtitle">{title}</Dialog.Title>
            <Dialog.Close asChild>
              <Button variant="ghost" size="icon" aria-label={t("close")}>
                <X aria-hidden className="size-5" />
              </Button>
            </Dialog.Close>
          </header>
          <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4 md:px-6">
            <ConsentGate onClose={onClose}>
              {request.mode === "webcam" ? (
                <WebcamView items={request.items} onPhoto={() => onMode("photo")} />
              ) : (
                <PhotoTryOn items={request.items} onWebcam={() => onMode("webcam")} />
              )}
            </ConsentGate>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function ConsentGate({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  const t = useTranslations("tryon.box");
  const errors = useTranslations("errors");
  const consent = useConsent();
  const client = useQueryClient();
  const { user } = useSession();
  const pause = useTryOn()?.pause;
  const retry = useRef<(() => void) | null>(null);
  // A later refusal asked for the consent again.
  const [asked, setAsked] = useState(false);
  const failure = consent.error;
  useEffect(() => {
    if (failure instanceof ApiError && PAUSING_CODES.has(failure.code)) pause?.();
  }, [failure, pause]);

  const requireConsent = useCallback<RequireConsent>(
    (again) => {
      retry.current = again;
      setAsked(true);
      void consent.refetch(); // the version in force may have changed
    },
    [consent],
  );

  if (consent.isPending) {
    return (
      <p role="status" className="py-8 text-center text-small text-muted">
        {t("loading")}
      </p>
    );
  }
  if (consent.error) {
    return (
      <div className="flex flex-col items-start gap-3">
        <Banner tone="danger">{errorMessage(errors, consent.error)}</Banner>
        <Button variant="outline" size="sm" onClick={() => void consent.refetch()}>
          {t("retry")}
        </Button>
      </div>
    );
  }

  const accepted = consent.data.accepted;
  const showDialog = (!accepted && !asked) || (asked && !consent.isFetching);

  function agreed() {
    client.setQueryData<Consent>(tryOnKey(user?.id, "consent"), (data) =>
      data ? { ...data, accepted: true } : data,
    );
    setAsked(false);
    const again = retry.current;
    retry.current = null;
    again?.();
  }

  function dismissed() {
    if (asked) {
      setAsked(false);
      retry.current = null;
    } else {
      onClose();
    }
  }

  return (
    <ConsentContext value={requireConsent}>
      {accepted || asked ? children : null}
      {showDialog ? (
        <ConsentDialog
          version={consent.data.terms_version}
          onAccepted={agreed}
          onDismiss={dismissed}
        />
      ) : null}
    </ConsentContext>
  );
}
