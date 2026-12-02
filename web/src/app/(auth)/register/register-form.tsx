"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent, type ReactNode } from "react";
import type { z } from "zod";

import { AuthHeading } from "@/components/auth/auth-heading";
import { CheckInbox } from "@/components/auth/check-inbox";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { TextField } from "@/components/ui/text-field";
import { ApiError, errorMessage } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/context";
import { check, refusedFields, registerSchema, type FieldMessages } from "@/lib/auth/forms";
import { userSchema } from "@/lib/auth/schemas";
import { useShowProblem } from "@/lib/show-element";
import { useHydrated } from "@/lib/use-hydrated";

const EMPTY = {
  full_name: "",
  email: "",
  phone: "",
  password: "",
  confirm_password: "",
  accept_terms: false,
};

export function RegisterForm() {
  const t = useTranslations("register");
  const fields = useTranslations("auth.fields");
  const validation = useTranslations("auth.validation");
  const errors = useTranslations("errors");
  const router = useRouter();
  const hydrated = useHydrated();
  const { session, coreApi } = useAuth();
  const { status } = useSession();
  const [values, setValues] = useState(EMPTY);
  const [invalid, setInvalid] = useState<FieldMessages<string>>({});
  const register = useMutation({
    mutationFn: async (input: z.infer<typeof registerSchema>) => {
      const user = await coreApi.request("/auth/register", {
        method: "POST",
        body: {
          full_name: input.full_name,
          email: input.email,
          password: input.password,
          phone: input.phone || undefined,
          accept_terms: input.accept_terms,
        },
        schema: userSchema,
      });
      // The account exists now: failing to sign in must not look like failing to register.
      const signInError = await session.login(input.email, input.password).then(
        () => null,
        (error: unknown) => error,
      );
      return { email: user.email, signInError };
    },
  });

  const form = useRef<HTMLFormElement>(null);
  useShowProblem(form, invalid, register.error);

  // Someone who is signed in has no use for the form (but just registered users stay here).
  const idle = register.isIdle;
  useEffect(() => {
    if (status === "signedIn" && idle) router.replace("/");
  }, [status, idle, router]);

  if (register.data) {
    return <CheckInbox email={register.data.email} signInError={register.data.signInError} />;
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (register.isPending) return;
    const checked = check(registerSchema, values);
    setInvalid(checked.errors ?? {});
    if (checked.data) register.mutate(checked.data);
    else register.reset();
  }

  const error = register.error;
  const code = error instanceof ApiError ? error.code : null;
  const refused = refusedFields(error, {
    full_name: "fullNameInvalid",
    email: "emailInvalid",
    phone: "phoneInvalid",
    password: "passwordInvalid",
    accept_terms: "termsRequired",
  });
  const wrong: FieldMessages<string> = { ...refused, ...invalid };
  const shownAtAField =
    code === "EMAIL_TAKEN" || code === "WEAK_PASSWORD" || Object.keys(refused).length > 0;

  const fieldError = (field: keyof typeof EMPTY) => {
    const key = wrong[field];
    return key ? validation(key) : undefined;
  };
  const text = (field: Exclude<keyof typeof EMPTY, "accept_terms">) => ({
    name: field,
    label: fields(LABELS[field]),
    value: values[field],
    onChange: (event: ChangeEvent<HTMLInputElement>) =>
      setValues({ ...values, [field]: event.target.value }),
    error: fieldError(field),
  });
  const link = (href: string) =>
    function inline(chunks: ReactNode) {
      return (
        <Link href={href} className="underline underline-offset-2">
          {chunks}
        </Link>
      );
    };

  return (
    <form
      ref={form}
      method="post"
      noValidate
      onSubmit={submit}
      aria-label={t("title")}
      className="mx-auto my-9 flex w-full max-w-100 flex-col gap-4 md:my-16"
    >
      <AuthHeading title={t("title")} subtitle={t("subtitle")} />
      {error && !shownAtAField ? (
        <Banner tone="danger">{errorMessage(errors, error)}</Banner>
      ) : null}
      <TextField {...text("full_name")} autoComplete="name" />
      <TextField
        {...text("email")}
        type="email"
        autoComplete="email"
        error={
          fieldError("email") ??
          (code === "EMAIL_TAKEN"
            ? t.rich("emailTaken", { login: link("/login"), reset: link("/reset-password") })
            : undefined)
        }
      />
      <TextField {...text("phone")} type="tel" autoComplete="tel" help={fields("optional")} />
      <TextField
        {...text("password")}
        type="password"
        autoComplete="new-password"
        help={fields("passwordHelp")}
        error={
          fieldError("password") ??
          (code === "WEAK_PASSWORD" ? errors("WEAK_PASSWORD") : undefined)
        }
      />
      <TextField {...text("confirm_password")} type="password" autoComplete="new-password" />
      <Checkbox
        name="accept_terms"
        label={t("terms")}
        checked={values.accept_terms}
        onChange={(event) => setValues({ ...values, accept_terms: event.target.checked })}
        error={fieldError("accept_terms")}
      />
      <Button
        type="submit"
        disabled={!hydrated || register.isPending}
        aria-busy={register.isPending}
      >
        {t("submit")}
      </Button>
      <p className="text-center text-small text-muted">{t("note")}</p>
      <p className="text-center text-small">
        {t.rich("haveAccount", {
          login: (chunks) => (
            <Link href="/login" className="text-wine underline underline-offset-2">
              {chunks}
            </Link>
          ),
        })}
      </p>
    </form>
  );
}

const LABELS = {
  full_name: "fullName",
  email: "email",
  phone: "phone",
  password: "password",
  confirm_password: "confirmPassword",
} as const;
