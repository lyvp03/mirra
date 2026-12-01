"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { PanelLink, PanelText, StatusPanel } from "@/components/auth/status-panel";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/ui/text-field";
import { ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";
import {
  check,
  forgotPasswordSchema,
  newPasswordSchema,
  refusedFields,
  type FieldMessages,
} from "@/lib/auth/forms";
import { useHydrated } from "@/lib/use-hydrated";

const BOX =
  "mx-auto my-9 flex w-full max-w-117 flex-col gap-4 border border-border p-6 md:my-12 md:p-8";

export function PasswordResetForm({ token }: { token: string }) {
  return token === "" ? <ForgotPasswordStep /> : <NewPasswordStep token={token} />;
}

function ForgotPasswordStep() {
  const t = useTranslations("resetPassword");
  const fields = useTranslations("auth.fields");
  const validation = useTranslations("auth.validation");
  const errors = useTranslations("errors");
  const hydrated = useHydrated();
  const { coreApi } = useAuth();
  const [email, setEmail] = useState("");
  const [invalid, setInvalid] = useState<FieldMessages<string>>({});
  const forgot = useMutation({
    mutationFn: async (body: { email: string }) => {
      await coreApi.request("/auth/password/forgot", { method: "POST", body });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (forgot.isPending) return;
    const checked = check(forgotPasswordSchema, { email });
    setInvalid(checked.errors ?? {});
    if (checked.data) forgot.mutate(checked.data);
    else forgot.reset();
  }

  const refused = refusedFields(forgot.error, { email: "emailInvalid" });
  const wrong = invalid.email ?? refused.email;

  return (
    <form method="post" noValidate onSubmit={submit} aria-label={t("forgotTitle")} className={BOX}>
      <h1 className="text-title-mobile md:text-title">{t("forgotTitle")}</h1>
      <p className="text-small text-muted">{t("forgotText")}</p>
      {forgot.error && !refused.email ? (
        <Banner tone="danger">{errorMessage(errors, forgot.error)}</Banner>
      ) : null}
      <TextField
        label={fields("email")}
        type="email"
        name="email"
        autoComplete="email"
        value={email}
        onChange={(event) => setEmail(event.target.value)}
        error={wrong && validation(wrong)}
      />
      <Button
        type="submit"
        disabled={!hydrated || forgot.isPending}
        aria-busy={forgot.isPending}
      >
        {t("forgotSubmit")}
      </Button>
      {forgot.isSuccess ? <Banner tone="info">{t("forgotSent")}</Banner> : null}
      <Link href="/login" className="text-center text-small underline underline-offset-4">
        {t("back")}
      </Link>
    </form>
  );
}

function NewPasswordStep({ token }: { token: string }) {
  const t = useTranslations("resetPassword");
  const fields = useTranslations("auth.fields");
  const validation = useTranslations("auth.validation");
  const errors = useTranslations("errors");
  const hydrated = useHydrated();
  const { session, coreApi } = useAuth();
  const [values, setValues] = useState({ new_password: "", confirm_password: "" });
  const [invalid, setInvalid] = useState<FieldMessages<string>>({});
  const reset = useMutation({
    mutationFn: async (newPassword: string) => {
      await coreApi.request("/auth/password/reset", {
        method: "POST",
        body: { token, new_password: newPassword },
      });
      // core-api has ended every session of this account (UC03). Find out whether ours was one.
      await session.restore();
      if (session.getState().status !== "signedIn") return;
      await session.refresh().catch((error: unknown) => {
        // Refused: the session is now forgotten, as expected. Unreachable: the next refresh
        // will tell. Either way the new password is saved.
        if (!(error instanceof ApiError)) throw error;
      });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (reset.isPending) return;
    const checked = check(newPasswordSchema, values);
    setInvalid(checked.errors ?? {});
    if (checked.data) reset.mutate(checked.data.new_password);
    else reset.reset();
  }

  const error = reset.error;
  const code = error instanceof ApiError ? error.code : null;
  const refused = refusedFields(error, { new_password: "passwordInvalid" });
  const badToken =
    code === "TOKEN_INVALID_OR_EXPIRED" ||
    (error instanceof ApiError && error.fieldErrors.some(({ field }) => field === "token"));
  const wrong: FieldMessages<string> = { ...refused, ...invalid };

  if (reset.isSuccess) {
    return (
      <StatusPanel tone="success" title={t("doneTitle")}>
        <PanelText>{t("doneText")}</PanelText>
        <Button asChild size="sm">
          <Link href="/login">{t("signIn")}</Link>
        </Button>
      </StatusPanel>
    );
  }
  if (badToken) {
    return (
      <StatusPanel tone="danger" title={t("invalidTitle")}>
        <PanelText>{t("invalidText")}</PanelText>
        <Button asChild size="sm">
          <Link href="/reset-password">{t("requestNew")}</Link>
        </Button>
        <PanelLink href="/login">{t("back")}</PanelLink>
      </StatusPanel>
    );
  }

  const shownAtAField = code === "WEAK_PASSWORD" || Boolean(refused.new_password);
  return (
    <form method="post" noValidate onSubmit={submit} aria-label={t("newTitle")} className={BOX}>
      <h1 className="text-title-mobile md:text-title">{t("newTitle")}</h1>
      {error && !shownAtAField ? (
        <Banner tone="danger">{errorMessage(errors, error)}</Banner>
      ) : null}
      <TextField
        label={fields("newPassword")}
        type="password"
        name="new_password"
        autoComplete="new-password"
        value={values.new_password}
        onChange={(event) => setValues({ ...values, new_password: event.target.value })}
        help={fields("passwordHelp")}
        error={
          wrong.new_password
            ? validation(wrong.new_password)
            : code === "WEAK_PASSWORD"
              ? errors("WEAK_PASSWORD")
              : undefined
        }
      />
      <TextField
        label={fields("confirmNewPassword")}
        type="password"
        name="confirm_password"
        autoComplete="new-password"
        value={values.confirm_password}
        onChange={(event) => setValues({ ...values, confirm_password: event.target.value })}
        error={wrong.confirm_password && validation(wrong.confirm_password)}
      />
      <Button type="submit" disabled={!hydrated || reset.isPending} aria-busy={reset.isPending}>
        {t("submit")}
      </Button>
      <p className="text-caption text-muted">{t("note")}</p>
    </form>
  );
}
