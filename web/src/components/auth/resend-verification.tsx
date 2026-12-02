"use client";

import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";

import { Button, type ButtonProps } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";

type ButtonLook = { label: string } & Pick<ButtonProps, "variant" | "size" | "className">;

/**
 * Sending the signed-in customer a new verification link (UC01.1). `about` says what an answer
 * belongs to, for a caller that outlives it.
 */
export function useResendVerification(about = "") {
  const { session, coreApi } = useAuth();
  return useMutation({
    mutationFn: async () => {
      // The link may have been opened elsewhere; then there is nothing to send.
      const user = await session.reload();
      if (user.email_verified) {
        await session.refresh(); // so the access token says verified too
        return { result: "verified" as const, about };
      }
      await coreApi.request("/auth/resend-verification", { method: "POST" });
      return { result: "sent" as const, about };
    },
  });
}

export function ResendVerification(look: ButtonLook) {
  return <ResendButton resend={useResendVerification()} {...look} />;
}

/** The button of a resending, and what came of it. */
export function ResendButton({
  resend,
  label,
  ...button
}: ButtonLook & { resend: ReturnType<typeof useResendVerification> }) {
  const t = useTranslations("resend");
  const errors = useTranslations("errors");

  if (resend.data) {
    return (
      <p role="status" className="text-small font-medium">
        {t(resend.data.result)}
      </p>
    );
  }
  return (
    <>
      <Button {...button} disabled={resend.isPending} onClick={() => resend.mutate()}>
        {label}
      </Button>
      {resend.error ? (
        <p role="alert" className="text-caption text-danger">
          {errorMessage(errors, resend.error)}
        </p>
      ) : null}
    </>
  );
}
