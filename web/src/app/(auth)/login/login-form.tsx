"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { AuthHeading } from "@/components/auth/auth-heading";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/ui/text-field";
import { isStaff } from "@/lib/admin/forms";
import { ApiError, errorMessage } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/context";
import {
  check,
  lockTime,
  loginSchema,
  refusedFields,
  type FieldMessages,
} from "@/lib/auth/forms";
import { useShowProblem } from "@/lib/show-element";
import { useHydrated } from "@/lib/use-hydrated";

/** @param next Where to go once signed in: a path of this site, checked by `safeNext`. */
export function LoginForm({ next = "/" }: { next?: string }) {
  const t = useTranslations("login");
  const fields = useTranslations("auth.fields");
  const validation = useTranslations("auth.validation");
  const errors = useTranslations("errors");
  const locale = useLocale();
  const router = useRouter();
  const hydrated = useHydrated();
  const { session } = useAuth();
  const { status, user } = useSession();
  const [values, setValues] = useState({ email: "", password: "" });
  const [invalid, setInvalid] = useState<FieldMessages<string>>({});
  const login = useMutation({
    mutationFn: (input: { email: string; password: string }) =>
      session.login(input.email, input.password),
  });

  // Signed in just now or already: back to the page that asked; without one, Staff and Admin to
  // the back office (ADR 0052) and everyone else to the shop.
  useEffect(() => {
    if (status === "signedIn") router.replace(next === "/" && isStaff(user) ? "/admin" : next);
  }, [status, user, router, next]);

  const form = useRef<HTMLFormElement>(null);
  useShowProblem(form, invalid, login.error);

  const busy = login.isPending || login.isSuccess;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const checked = check(loginSchema, values);
    setInvalid(checked.errors ?? {});
    if (checked.data) login.mutate(checked.data);
    else login.reset();
  }

  const error = login.error;
  const code = error instanceof ApiError ? error.code : null;
  const refused = refusedFields(error, { email: "emailInvalid", password: "passwordInvalid" });
  const wrong = { ...refused, ...invalid };

  function passwordError() {
    if (wrong.password) return validation(wrong.password);
    if (code !== "INVALID_CREDENTIALS") return undefined;
    const left = (error as ApiError).problem.attempts_remaining;
    return typeof left === "number"
      ? t("wrongPassword", { count: left })
      : errors("INVALID_CREDENTIALS");
  }

  function banner() {
    if (!error || code === "INVALID_CREDENTIALS" || Object.keys(refused).length) return null;
    const time =
      code === "LOGIN_TEMPORARILY_LOCKED"
        ? lockTime((error as ApiError).problem.locked_until, locale)
        : null;
    return (
      <Banner tone="danger">
        {time
          ? t.rich("locked", {
              time,
              reset: (chunks) => (
                <Link href="/reset-password" className="underline underline-offset-2">
                  {chunks}
                </Link>
              ),
            })
          : errorMessage(errors, error)}
      </Banner>
    );
  }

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
      {banner()}
      <TextField
        label={fields("email")}
        type="email"
        name="email"
        autoComplete="username"
        value={values.email}
        onChange={(event) => setValues({ ...values, email: event.target.value })}
        error={wrong.email && validation(wrong.email)}
      />
      <TextField
        label={fields("password")}
        type="password"
        name="password"
        autoComplete="current-password"
        value={values.password}
        onChange={(event) => setValues({ ...values, password: event.target.value })}
        error={passwordError()}
        aside={
          <Link href="/reset-password" className="text-small underline underline-offset-4">
            {t("forgot")}
          </Link>
        }
      />
      <Button type="submit" disabled={!hydrated || busy} aria-busy={busy}>
        {t("submit")}
      </Button>
      <p className="text-center text-small">
        {t.rich("noAccount", {
          register: (chunks) => (
            <Link href="/register" className="text-wine underline underline-offset-2">
              {chunks}
            </Link>
          ),
        })}
      </p>
    </form>
  );
}
