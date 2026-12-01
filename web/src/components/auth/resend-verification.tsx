"use client";

import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";

import { Button, type ButtonProps } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";

/** Sends the signed-in customer a new verification link (UC01.1). */
export function ResendVerification({
  label,
  ...button
}: { label: string } & Pick<ButtonProps, "variant" | "size" | "className">) {
  const t = useTranslations("resend");
  const errors = useTranslations("errors");
  const { session, coreApi } = useAuth();
  const resend = useMutation({
    mutationFn: async () => {
      // The link may have been opened elsewhere; then there is nothing to send.
      const user = await session.reload();
      if (user.email_verified) {
        await session.refresh(); // so the access token says verified too
        return "verified";
      }
      await coreApi.request("/auth/resend-verification", { method: "POST" });
      return "sent";
    },
  });

  if (resend.data) {
    return (
      <p role="status" className="text-small font-medium">
        {t(resend.data)}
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
