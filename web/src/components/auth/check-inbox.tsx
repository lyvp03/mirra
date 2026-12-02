"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useRef } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { showElement } from "@/lib/show-element";

import { ResendVerification } from "./resend-verification";
import { PanelLink, PanelText, StatusPanel } from "./status-panel";

/** S13, state 1: the account exists and the link is on its way. */
export function CheckInbox({ email, signInError }: { email: string; signInError?: unknown }) {
  const t = useTranslations("checkInbox");
  const verified = useTranslations("verifyEmail");
  const resend = useTranslations("resend");
  const errors = useTranslations("errors");
  const { status, user } = useSession();
  // The panel takes the place of a long form: the window may still be at its bottom.
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (heading.current) showElement(heading.current);
  }, []);

  if (user?.email_verified) {
    return (
      <StatusPanel tone="success" title={verified("successTitle")}>
        <PanelText>{verified("successText")}</PanelText>
        <PanelLink href="/">{verified("home")}</PanelLink>
      </StatusPanel>
    );
  }
  return (
    <StatusPanel tone="mail" title={t("title")} titleRef={heading}>
      <PanelText>
        {t.rich("sent", {
          email,
          b: (chunks) => <b className="font-semibold wrap-anywhere text-foreground">{chunks}</b>,
        })}
      </PanelText>
      <PanelText>{t("note")}</PanelText>
      {signInError ? <Banner tone="danger">{errorMessage(errors, signInError)}</Banner> : null}
      {status === "signedIn" ? (
        <ResendVerification label={resend("action")} variant="outline" size="sm" />
      ) : null}
      {status === "guest" ? (
        <>
          <PanelText>{t("signInToResend")}</PanelText>
          <Button asChild variant="outline" size="sm">
            <Link href="/login">{verified("signIn")}</Link>
          </Button>
        </>
      ) : null}
      <PanelLink href="/">{verified("home")}</PanelLink>
    </StatusPanel>
  );
}
