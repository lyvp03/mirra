"use client";

// "Thử đồ AI" of S04 (plan C10 rule 3; B9 UC12 decision table R1–R5): hidden when try-on is off,
// the product cannot be tried on, or for Staff and Admin; a sign-in link for a guest (R1);
// locked with the reason before the e-mail is verified (R2); locked at no quota left (R3) or
// after a budget or provider error (R4, D9); otherwise the photo try-on (R5), and the webcam
// while ai-service says one is available.
import { Camera, ImageUp } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { loginHref } from "@/lib/auth/next";
import { useTryOn, useTryOnAccess, type TryOnItem } from "@/lib/tryon/context";
import { useQuota, useWebcamAvailability } from "@/lib/tryon/queries";

export function TryOnEntry({ item, enabled }: { item: TryOnItem; enabled: boolean }) {
  const t = useTranslations("tryon.entry");
  const format = useFormatter();
  const pathname = usePathname();
  const tryOn = useTryOn();
  const access = useTryOnAccess(enabled);
  const ready = access === "ready";
  const quota = useQuota(ready);
  const webcam = useWebcamAvailability(ready && tryOn?.settings.webcamEnabled !== false);

  if (access === "hidden" || !tryOn) return null;
  const noQuota = (quota.data?.image_remaining ?? 1) <= 0;

  return (
    <section
      aria-labelledby="tryon-entry-title"
      className="flex flex-col gap-3 border border-border bg-ai-light p-4"
    >
      <div className="flex items-center gap-2">
        <Badge tone="ai">{t("badge")}</Badge>
        <h2 id="tryon-entry-title" className="text-small font-semibold">
          {t("title")}
        </h2>
      </div>
      <p className="text-caption text-muted">{t("text")}</p>

      {access === "guest" ? (
        <Button asChild variant="outline">
          <Link href={loginHref(pathname)}>{t("signIn")}</Link>
        </Button>
      ) : (
        <div className="grid gap-2 sm:grid-cols-2">
          <Button
            disabled={!ready || noQuota}
            aria-describedby={ready && !noQuota ? undefined : "tryon-entry-reason"}
            onClick={() => tryOn.open({ items: [item], mode: "photo" })}
          >
            <ImageUp aria-hidden className="size-4" />
            {access === "paused" ? t("paused") : t("photo")}
          </Button>
          {ready && webcam.data?.available ? (
            <Button variant="outline" onClick={() => tryOn.open({ items: [item], mode: "webcam" })}>
              <Camera aria-hidden className="size-4" />
              {t("webcam")}
            </Button>
          ) : null}
        </div>
      )}

      {access === "unverified" ? (
        <p id="tryon-entry-reason" className="text-caption text-warning">
          {t("unverified")}
        </p>
      ) : access === "paused" ? (
        <p id="tryon-entry-reason" className="text-caption text-warning">
          {t("pausedText")}
        </p>
      ) : ready && noQuota && quota.data ? (
        <p id="tryon-entry-reason" className="text-caption text-warning">
          {t("noQuota", {
            limit: tryOn.settings.dailyImageQuota,
            time: format.dateTime(new Date(quota.data.reset_at), {
              dateStyle: "short",
              timeStyle: "short",
            }),
          })}
        </p>
      ) : ready && quota.data ? (
        <p className="text-caption text-muted">
          {t("quota", {
            image: quota.data.image_remaining,
            imageLimit: tryOn.settings.dailyImageQuota,
          })}
        </p>
      ) : null}
    </section>
  );
}
