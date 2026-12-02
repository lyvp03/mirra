"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo, useRef, useState, type FormEvent } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/ui/text-field";
import { ApiError, errorMessage } from "@/lib/api";
import { createAccountApi } from "@/lib/account/api";
import { passwordChangeSchema, profileSchema } from "@/lib/account/forms";
import type { ProfileInput } from "@/lib/account/schemas";
import { useAuth, useSession } from "@/lib/auth/context";
import { check, refusedFields, type FieldMessages } from "@/lib/auth/forms";
import type { User } from "@/lib/auth/schemas";
import { useShowProblem } from "@/lib/show-element";
import { useHydrated } from "@/lib/use-hydrated";
import { cn } from "@/lib/utils";

/** Screen S15: the profile, a new password, and what happens to the account's data. */
export function ProfileScreen() {
  const t = useTranslations("profile");
  const { user } = useSession();
  if (!user) return null;
  return (
    <div className="flex max-w-160 flex-col gap-8">
      <h1 className="text-title-mobile md:text-title">{t("title")}</h1>
      {/* Keyed: another account starts from its own values. */}
      <ProfileForm key={user.id} user={user} />
      <hr className="border-border" />
      <PasswordForm key={`password-${user.id}`} />
      <hr className="border-border" />
      <section aria-labelledby="account-data" className="flex flex-col gap-2">
        <h2 id="account-data" className="text-subtitle">
          {t("dataTitle")}
        </h2>
        <p className="text-small text-muted">{t("dataText")}</p>
        <Link href="/faq" className="self-start text-small underline underline-offset-4">
          {t("policy")}
        </Link>
      </section>
    </div>
  );
}

function ProfileForm({ user }: { user: User }) {
  const t = useTranslations("profile");
  const fields = useTranslations("auth.fields");
  const validation = useTranslations("auth.validation");
  const errors = useTranslations("errors");
  const hydrated = useHydrated();
  const { session, coreApi } = useAuth();
  const api = useMemo(() => createAccountApi(coreApi), [coreApi]);
  const [values, setValues] = useState({ full_name: user.full_name, phone: user.phone ?? "" });
  const [invalid, setInvalid] = useState<FieldMessages<string>>({});
  const save = useMutation({
    mutationFn: async (input: ProfileInput) => {
      const saved = await api.updateProfile(input);
      await session.reload(); // the header and the greeting show the new name
      return saved;
    },
    onSuccess: (saved) => setValues({ full_name: saved.full_name, phone: saved.phone ?? "" }),
  });
  const form = useRef<HTMLFormElement>(null);
  useShowProblem(form, invalid, save.error);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (save.isPending) return;
    const checked = check(profileSchema, values);
    setInvalid(checked.errors ?? {});
    if (checked.data) save.mutate(checked.data);
    else save.reset();
  }

  const refused = refusedFields(save.error, {
    full_name: "fullNameInvalid",
    phone: "phoneInvalid",
  });
  const wrong: FieldMessages<string> = { ...refused, ...invalid };
  const fieldError = (field: "full_name" | "phone") => {
    const key = wrong[field];
    return key ? validation(key) : undefined;
  };

  return (
    <form
      ref={form}
      noValidate
      onSubmit={submit}
      aria-label={t("title")}
      className="flex flex-col gap-4"
    >
      {save.error && !Object.keys(refused).length ? (
        <Banner tone="danger">{errorMessage(errors, save.error)}</Banner>
      ) : null}
      {save.isSuccess ? <Banner tone="info">{t("saved")}</Banner> : null}
      <TextField
        name="full_name"
        label={fields("fullName")}
        autoComplete="name"
        value={values.full_name}
        onChange={(event) => setValues({ ...values, full_name: event.target.value })}
        error={fieldError("full_name")}
      />
      <div className="grid gap-4 md:grid-cols-2">
        <TextField
          name="email"
          label={fields("email")}
          type="email"
          value={user.email}
          readOnly
          className="bg-surface hover:border-border"
          help={
            <span className={cn(user.email_verified ? "text-success" : "text-warning")}>
              {user.email_verified ? t("verified") : t("unverified")}
            </span>
          }
        />
        <TextField
          name="phone"
          label={fields("phone")}
          type="tel"
          autoComplete="tel"
          value={values.phone}
          onChange={(event) => setValues({ ...values, phone: event.target.value })}
          error={fieldError("phone")}
          help={fields("optional")}
        />
      </div>
      <Button
        type="submit"
        disabled={!hydrated || save.isPending}
        aria-busy={save.isPending}
        className="self-start"
      >
        {t("save")}
      </Button>
    </form>
  );
}

const NO_PASSWORDS = { current_password: "", new_password: "", confirm_password: "" };

function PasswordForm() {
  const t = useTranslations("profile");
  const fields = useTranslations("auth.fields");
  const validation = useTranslations("auth.validation");
  const errors = useTranslations("errors");
  const hydrated = useHydrated();
  const { session } = useAuth();
  const [values, setValues] = useState(NO_PASSWORDS);
  const [invalid, setInvalid] = useState<FieldMessages<string>>({});
  const change = useMutation({
    mutationFn: (input: { current_password: string; new_password: string }) =>
      session.changePassword(input.current_password, input.new_password),
    onSuccess: () => setValues(NO_PASSWORDS),
  });
  const form = useRef<HTMLFormElement>(null);
  useShowProblem(form, invalid, change.error);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (change.isPending) return;
    const checked = check(passwordChangeSchema, values);
    setInvalid(checked.errors ?? {});
    if (checked.data) change.mutate(checked.data);
    else change.reset();
  }

  const code = change.error instanceof ApiError ? change.error.code : null;
  const refused = refusedFields(change.error, {
    current_password: "passwordInvalid",
    new_password: "passwordInvalid",
  });
  const wrong: FieldMessages<string> = { ...refused, ...invalid };
  const fieldError = (field: keyof typeof NO_PASSWORDS) => {
    const key = wrong[field];
    return key ? validation(key) : undefined;
  };
  const shownAtAField =
    code === "INVALID_CREDENTIALS" || code === "WEAK_PASSWORD" || Object.keys(refused).length > 0;
  const text = (field: keyof typeof NO_PASSWORDS) => ({
    name: field,
    type: "password",
    value: values[field],
    onChange: (event: { target: { value: string } }) =>
      setValues({ ...values, [field]: event.target.value }),
  });

  return (
    <form
      ref={form}
      noValidate
      onSubmit={submit}
      aria-labelledby="password-title"
      className="flex flex-col gap-4"
    >
      <h2 id="password-title" className="text-subtitle">
        {t("passwordTitle")}
      </h2>
      {change.error && !shownAtAField ? (
        <Banner tone="danger">{errorMessage(errors, change.error)}</Banner>
      ) : null}
      {change.isSuccess ? <Banner tone="info">{t("passwordChanged")}</Banner> : null}
      <TextField
        {...text("current_password")}
        label={t("currentPassword")}
        autoComplete="current-password"
        error={
          fieldError("current_password") ??
          (code === "INVALID_CREDENTIALS" ? t("wrongPassword") : undefined)
        }
      />
      <div className="grid gap-4 md:grid-cols-2">
        <TextField
          {...text("new_password")}
          label={fields("newPassword")}
          autoComplete="new-password"
          help={fields("passwordHelp")}
          error={
            fieldError("new_password") ??
            (code === "WEAK_PASSWORD" ? errors("WEAK_PASSWORD") : undefined)
          }
        />
        <TextField
          {...text("confirm_password")}
          label={fields("confirmNewPassword")}
          autoComplete="new-password"
          error={fieldError("confirm_password")}
        />
      </div>
      <Button
        type="submit"
        variant="outline"
        disabled={!hydrated || change.isPending}
        aria-busy={change.isPending}
        className="self-start"
      >
        {t("changePassword")}
      </Button>
    </form>
  );
}
