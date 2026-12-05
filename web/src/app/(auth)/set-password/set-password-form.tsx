"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { PanelText, StatusPanel } from "@/components/auth/status-panel";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/ui/text-field";
import { ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";
import { check, newPasswordSchema, refusedFields, type FieldMessages } from "@/lib/auth/forms";
import { useHydrated } from "@/lib/use-hydrated";

const BOX =
  "mx-auto my-9 flex w-full max-w-117 flex-col gap-4 border border-border p-6 md:my-12 md:p-8";

/**
 * The new password step of the reset form (S14), for an invited staff member: `POST
 * /auth/password/set` turns the INVITED account ACTIVE and verified, then she signs in.
 */
export function SetPasswordForm({ token }: { token: string }) {
  const t = useTranslations("setPassword");
  const fields = useTranslations("auth.fields");
  const validation = useTranslations("auth.validation");
  const errors = useTranslations("errors");
  const hydrated = useHydrated();
  const { coreApi } = useAuth();
  const [values, setValues] = useState({ new_password: "", confirm_password: "" });
  const [invalid, setInvalid] = useState<FieldMessages<string>>({});
  const save = useMutation({
    mutationFn: async (password: string) => {
      await coreApi.request("/auth/password/set", { method: "POST", body: { token, password } });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (save.isPending) return;
    const checked = check(newPasswordSchema, values);
    setInvalid(checked.errors ?? {});
    if (checked.data) save.mutate(checked.data.new_password);
    else save.reset();
  }

  const error = save.error;
  const code = error instanceof ApiError ? error.code : null;
  const refused = refusedFields(error, { password: "passwordInvalid" });
  const badToken =
    token === "" ||
    code === "TOKEN_INVALID_OR_EXPIRED" ||
    (error instanceof ApiError && error.fieldErrors.some(({ field }) => field === "token"));

  if (save.isSuccess) {
    return (
      <StatusPanel tone="success" title={t("doneTitle")}>
        <PanelText>{t("doneText")}</PanelText>
        <Button asChild size="sm">
          <Link href="/login?next=%2Fadmin">{t("signIn")}</Link>
        </Button>
      </StatusPanel>
    );
  }
  if (badToken) {
    return (
      <StatusPanel tone="danger" title={t("invalidTitle")}>
        <PanelText>{t("invalidText")}</PanelText>
        <Button asChild size="sm">
          <Link href="/login">{t("signIn")}</Link>
        </Button>
      </StatusPanel>
    );
  }

  const weak = code === "WEAK_PASSWORD" || Boolean(refused.password);
  const passwordError = invalid.new_password
    ? validation(invalid.new_password)
    : refused.password
      ? validation(refused.password)
      : code === "WEAK_PASSWORD"
        ? errors("WEAK_PASSWORD")
        : undefined;
  return (
    <form method="post" noValidate onSubmit={submit} aria-label={t("title")} className={BOX}>
      <h1 className="text-title-mobile md:text-title">{t("title")}</h1>
      <p className="text-small text-muted">{t("text")}</p>
      {error && !weak ? <Banner tone="danger">{errorMessage(errors, error)}</Banner> : null}
      <TextField
        label={fields("newPassword")}
        type="password"
        name="new_password"
        autoComplete="new-password"
        value={values.new_password}
        onChange={(event) => setValues({ ...values, new_password: event.target.value })}
        help={fields("passwordHelp")}
        error={passwordError}
      />
      <TextField
        label={fields("confirmNewPassword")}
        type="password"
        name="confirm_password"
        autoComplete="new-password"
        value={values.confirm_password}
        onChange={(event) => setValues({ ...values, confirm_password: event.target.value })}
        error={invalid.confirm_password && validation(invalid.confirm_password)}
      />
      <Button type="submit" disabled={!hydrated || save.isPending} aria-busy={save.isPending}>
        {t("submit")}
      </Button>
      <p className="text-caption text-muted">{t("note")}</p>
    </form>
  );
}
