/**
 * What the account forms check before sending. The rules repeat core-api's (B1 6-2, plan C1 2.5),
 * which stays the judge. Issue messages are keys of `auth.validation` in `messages/*.json`.
 */
import { z } from "zod";

import { ApiError } from "@/lib/api/errors";

import type en from "../../../messages/en.json";

export type ValidationKey = keyof typeof en.auth.validation;
export type FieldMessages<Field extends string> = Partial<Record<Field, ValidationKey>>;

const PASSWORD_MIN = 8;
const PASSWORD_MAX = 128;
const NAME_MAX = 100;
const EMAIL_MAX = 255;
// core-api's pattern (`domain/accounts.py`): atoms joined by single dots on both sides of one
// "@". Refused too: what a mail library reads as a list or a display name, and control characters.
const ATOM = String.raw`[^@.\s,;:<>()\[\]\\"\x00-\x1f\x7f]+`;
const EMAIL = new RegExp(String.raw`^${ATOM}(\.${ATOM})*@${ATOM}(\.${ATOM})+$`);
const PHONE_OR_NOTHING = /^(\+?\d{9,14})?$/;

// core-api counts characters (code points), not the UTF-16 units of `String.length`.
const characters = (value: string) => [...value].length;
const message = (key: ValidationKey) => key;

// A field may collect several issues; `check` reports the first.
/** An e-mail address as core-api accepts one; also the guest's at checkout (C5). */
export const emailSchema = z
  .string()
  .trim()
  .min(1, message("emailRequired"))
  .max(EMAIL_MAX, message("emailInvalid"))
  .regex(EMAIL, message("emailInvalid"));

const newPassword = z
  .string()
  .refine((value) => characters(value) >= PASSWORD_MIN, message("passwordTooShort"))
  .refine((value) => characters(value) <= PASSWORD_MAX, message("passwordTooLong"));

// The repeated password is checked even while other fields are still wrong.
const mismatch = () => ({
  path: ["confirm_password"],
  error: message("passwordMismatch"),
  when: () => true,
});

export const loginSchema = z.object({
  email: emailSchema,
  // No minimum: the rule for new passwords must not tell anything about existing ones.
  password: z
    .string()
    .min(1, message("passwordRequired"))
    .refine((value) => characters(value) <= PASSWORD_MAX, message("passwordTooLong")),
});

export const registerSchema = z
  .object({
    full_name: z
      .string()
      .trim()
      .min(1, message("fullNameRequired"))
      .refine((value) => characters(value) <= NAME_MAX, message("fullNameTooLong")),
    email: emailSchema,
    phone: z.string().trim().regex(PHONE_OR_NOTHING, message("phoneInvalid")),
    password: newPassword,
    confirm_password: z.string(),
    accept_terms: z.boolean().refine((accepted) => accepted, message("termsRequired")),
  })
  .refine((values) => values.password === values.confirm_password, mismatch());

export const forgotPasswordSchema = z.object({ email: emailSchema });

export const newPasswordSchema = z
  .object({ new_password: newPassword, confirm_password: z.string() })
  .refine((values) => values.new_password === values.confirm_password, mismatch());

export type Checked<T> =
  | { data: T; errors: null }
  | { data: null; errors: FieldMessages<string> };

/** The cleaned values, or the first problem of each field. */
export function check<T>(schema: z.ZodType<T>, values: unknown): Checked<T> {
  const result = schema.safeParse(values);
  if (result.success) return { data: result.data, errors: null };
  const errors: FieldMessages<string> = {};
  for (const issue of result.error.issues) {
    errors[String(issue.path[0])] ??= issue.message as ValidationKey;
  }
  return { data: null, errors };
}

/**
 * The fields core-api refused (`VALIDATION_ERROR`). Its own texts are for developers, so each
 * known field gets ours.
 */
export function refusedFields<Field extends string>(
  error: unknown,
  texts: Record<Field, ValidationKey>,
): FieldMessages<Field> {
  const fields: FieldMessages<Field> = {};
  if (!(error instanceof ApiError) || error.code !== "VALIDATION_ERROR") return fields;
  for (const { field } of error.fieldErrors) {
    if (Object.hasOwn(texts, field)) fields[field as Field] = texts[field as Field];
  }
  return fields;
}

/** When the sign-in lock ends, on the clock of this device; rounded up to a whole minute. */
export function lockTime(lockedUntil: unknown, locale: string): string | null {
  const until = typeof lockedUntil === "string" ? Date.parse(lockedUntil) : Number.NaN;
  if (Number.isNaN(until)) return null;
  const minute = 60_000;
  return new Intl.DateTimeFormat(locale, {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(Math.ceil(until / minute) * minute);
}
