/**
 * What the checkout and the cancel dialog check before sending. The rules repeat core-api's
 * (plan C5 section 2), which stays the judge. Messages are keys: of `auth.validation` for the
 * e-mail, `addresses.validation` for the address, `orders.cancel` for the reason.
 */
import { z } from "zod";

import { addressFormSchema, type AddressValidationKey } from "@/lib/account/forms";
import type { FieldError } from "@/lib/api/errors";
import { emailSchema, type ValidationKey } from "@/lib/auth/forms";

import type en from "../../../messages/en.json";

import { CANCEL_REASON_MAX } from "./schemas";

export type CancelKey = keyof typeof en.orders.cancel;

// core-api counts characters (code points), not the UTF-16 units of `String.length`.
const characters = (value: string) => [...value].length;

/** The address a guest fills, or a Customer's new one: the form's fields without the default. */
export const checkoutAddressSchema = addressFormSchema.omit({ is_default: true });
export type CheckoutAddressValues = z.input<typeof checkoutAddressSchema>;

export const EMPTY_ADDRESS: CheckoutAddressValues = {
  receiver_name: "",
  phone: "",
  province_code: "",
  ward_code: "",
  street: "",
};

export const guestEmailSchema = z.object({ guest_email: emailSchema });

export const cancelReasonSchema = z.object({
  reason: z
    .string()
    .trim()
    .min(1, "reasonRequired" satisfies CancelKey)
    .refine((value) => characters(value) <= CANCEL_REASON_MAX, "reasonTooLong" satisfies CancelKey),
});

/** The fields of the order body core-api may refuse, as the form names them. */
export type CheckoutField =
  | "guest_email"
  | "receiver_name"
  | "phone"
  | "province_code"
  | "ward_code"
  | "street";

export type CheckoutProblems = Partial<
  Record<CheckoutField, { ns: "auth" | "addresses"; key: ValidationKey | AddressValidationKey }>
>;

/** `errors[].field` of `POST /orders` → the field of the form and the text for it. */
export const REFUSED_FIELDS: Record<string, [CheckoutField, CheckoutProblems[CheckoutField]]> = {
  guest_email: ["guest_email", { ns: "auth", key: "emailInvalid" }],
  "address.receiver_name": ["receiver_name", { ns: "addresses", key: "receiverInvalid" }],
  "address.receiver_phone": ["phone", { ns: "addresses", key: "phoneInvalid" }],
  "address.ward_code": ["ward_code", { ns: "addresses", key: "wardInvalid" }],
  "address.street": ["street", { ns: "addresses", key: "streetInvalid" }],
};

/** `lines.{i}` of an `OUT_OF_STOCK` answer → `i`. */
export function refusedLineIndexes(fields: FieldError[]): number[] {
  return fields
    .map(({ field }) => /^lines\.(\d+)/.exec(field)?.[1])
    .filter((index): index is string => index !== undefined)
    .map(Number);
}

export type KeyKeeper = {
  /**
   * The `Idempotency-Key` for `body`: the one minted when this very body was first seen, a new
   * one as soon as the body differs (ADR 0025: one key per checkout attempt).
   */
  for(body: object): string;
};

/** Keeps one key per body; `newKey` is a UUID unless a test says otherwise. */
export function createKeyKeeper(newKey: () => string = () => crypto.randomUUID()): KeyKeeper {
  let last: { json: string; key: string } | null = null;
  return {
    for(body) {
      const json = JSON.stringify(body);
      if (!last || last.json !== json) last = { json, key: newKey() };
      return last.key;
    },
  };
}
