"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { ResendVerification } from "@/components/auth/resend-verification";
import { PanelLink, PanelText, StatusPanel } from "@/components/auth/status-panel";
import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/context";

export function VerifyEmailPanel({ token }: { token: string }) {
  const t = useTranslations("verifyEmail");
  const errors = useTranslations("errors");
  const { session, coreApi } = useAuth();
  const { status, user } = useSession();

  // A link works once. As a query keyed by the token it is sent once, however often React
  // mounts this screen.
  const verification = useQuery({
    queryKey: ["verify-email", token],
    enabled: token !== "",
    queryFn: async () => {
      await coreApi.request("/auth/verify-email", { method: "POST", body: { token } });
      await session.restore();
      if (session.getState().status !== "signedIn") return { refreshError: null };
      // So the access token says verified too. The e-mail is verified even if this fails.
      return session.refresh().then(
        () => ({ refreshError: null }),
        (refreshError: unknown) => ({ refreshError }),
      );
    },
    retry: false,
    staleTime: Infinity,
    gcTime: Infinity,
    refetchOnMount: false,
    retryOnMount: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });

  const signIn = (
    <Button asChild size="sm">
      <Link href="/login">{t("signIn")}</Link>
    </Button>
  );

  if (verification.isSuccess) {
    const { refreshError } = verification.data;
    return (
      <StatusPanel tone="success" title={t("successTitle")}>
        <PanelText>{t("successText")}</PanelText>
        {refreshError ? (
          <p role="alert" className="text-caption text-danger">
            {errorMessage(errors, refreshError)}
          </p>
        ) : null}
        {status === "guest" ? signIn : null}
        <PanelLink href="/">{t("home")}</PanelLink>
      </StatusPanel>
    );
  }

  const code = verification.error instanceof ApiError ? verification.error.code : null;
  const badLink =
    token === "" || code === "TOKEN_INVALID_OR_EXPIRED" || code === "VALIDATION_ERROR";

  if (badLink) {
    const verified = user?.email_verified === true;
    return (
      <StatusPanel tone="danger" title={t("invalidTitle")}>
        {status === "guest" ? (
          <>
            <PanelText>{t("invalidGuestText")}</PanelText>
            {signIn}
          </>
        ) : null}
        {user && !verified ? (
          <>
            <PanelText>{t("invalidText")}</PanelText>
            <ResendVerification label={t("resend")} size="sm" />
          </>
        ) : null}
        {verified ? <PanelText>{t("alreadyVerified")}</PanelText> : null}
        <PanelLink href="/">{t("home")}</PanelLink>
      </StatusPanel>
    );
  }

  if (verification.error && !verification.isFetching) {
    return (
      <StatusPanel tone="danger" title={t("errorTitle")}>
        <PanelText>{errorMessage(errors, verification.error)}</PanelText>
        <Button size="sm" onClick={() => void verification.refetch()}>
          {t("retry")}
        </Button>
        <PanelLink href="/">{t("home")}</PanelLink>
      </StatusPanel>
    );
  }

  return (
    <StatusPanel tone="mail" title={<span role="status">{t("checking")}</span>} />
  );
}
