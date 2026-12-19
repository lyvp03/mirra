/**
 * What the staff screens decide before asking core-api, which stays the judge (B5 2-6): who may
 * open `/admin`, and what each form checks before sending (plan C7). Which transitions an order
 * offers comes from core (`AdminOrderDetail.actions`), not from here. Messages are keys of
 * `admin.validation`.
 */
import { z } from "zod";

import { ApiError } from "@/lib/api/errors";
import type { User } from "@/lib/auth/schemas";

import type en from "../../../messages/en.json";

import { adjustReasonSchema, type AdjustReason } from "./schemas";

export type AdminValidationKey = keyof typeof en.admin.validation;

export type StaffRole = "STAFF" | "ADMIN";

/** Staff and Admin work here; a Customer is sent away (ADR 0015). */
export function isStaff(user: User | null): user is User & { role: StaffRole } {
  return user?.role === "STAFF" || user?.role === "ADMIN";
}

/** Only an Admin sees and settles the refunds (B5 3-4, UC23.2). */
export const canRefund = (user: User | null) => user?.role === "ADMIN";

export type AdminFieldMessages<Field extends string> = Partial<Record<Field, AdminValidationKey>>;

/**
 * The fields core-api refused (`VALIDATION_ERROR`), each with our text (its own is for
 * developers); `refusedFields` of `lib/auth/forms` for the staff messages.
 */
export function refusedAdminFields<Field extends string>(
  error: unknown,
  texts: Record<Field, AdminValidationKey>,
): AdminFieldMessages<Field> {
  const fields: AdminFieldMessages<Field> = {};
  if (!(error instanceof ApiError) || error.code !== "VALIDATION_ERROR") return fields;
  for (const { field } of error.fieldErrors) {
    if (Object.hasOwn(texts, field)) fields[field as Field] = texts[field as Field];
  }
  return fields;
}

const message = (key: AdminValidationKey) => key;
// core-api counts characters (code points), not the UTF-16 units of `String.length`.
const characters = (value: string) => [...value].length;

export const TRACKING_MAX = 50;
export const REASON_MAX = 255; // `order_status_history.note` (ADR 0025 D7)
export const NOTE_MAX = 255; // `inventory_ledger.note` (B4 4.15)
export const TXN_REF_MAX = 100;

const required = (max: number, empty: AdminValidationKey, tooLong: AdminValidationKey) =>
  z
    .string()
    .trim()
    .min(1, message(empty))
    .refine((value) => characters(value) <= max, message(tooLong));

const optional = (max: number, tooLong: AdminValidationKey) =>
  z
    .string()
    .trim()
    .refine((value) => characters(value) <= max, message(tooLong));

/** `POST .../ship`: the parcel number may be added later (UC20.3), so it is optional. */
export const shipSchema = z.object({
  tracking_no: optional(TRACKING_MAX, "trackingTooLong"),
});

/** `POST .../cancel` and `.../delivery-failed`. */
export const reasonSchema = z.object({
  reason: required(REASON_MAX, "reasonRequired", "reasonTooLong"),
});

/** The same where there is nothing to choose from: a failed delivery, a lock. */
export const typedReasonSchema = z.object({
  reason: required(REASON_MAX, "reasonEmpty", "reasonTooLong"),
});

/** `POST .../confirm` of a guest's COD order: the call must have been made (BR13). */
export const phoneCheckSchema = z.object({
  phone_call_checked: z.boolean().refine((checked) => checked, message("phoneCheckRequired")),
});

/** `POST /admin/payments/{id}/refund`. */
export const refundSchema = z.object({
  refund_txn_ref: required(TXN_REF_MAX, "txnRefRequired", "txnRefTooLong"),
  note: optional(NOTE_MAX, "noteTooLong"),
});

export type AdjustInput = { delta: string; reason: AdjustReason; note: string };

/**
 * `POST /admin/inventory/adjustments` for a variant with `stock` on hand: a whole number other
 * than zero, received stock only upwards, a note for every adjustment, and never below zero
 * afterwards (UC19.2; core answers `INVALID_QUANTITY` for the last one too).
 */
export function adjustSchema(stock: number) {
  return z
    .object({
      delta: z
        .string()
        .trim()
        .regex(/^[+-]?\d+$/, message("deltaInvalid"))
        .transform(Number)
        .refine((value) => value !== 0, message("deltaInvalid"))
        .refine((value) => Math.abs(value) <= 1_000_000, message("deltaInvalid")),
      reason: adjustReasonSchema,
      note: optional(NOTE_MAX, "noteTooLong"),
    })
    .refine((v) => typeof v.delta !== "number" || v.reason !== "RECEIVE" || v.delta > 0, {
      path: ["delta"],
      error: message("receiveNegative"),
      when: () => true,
    })
    .refine((v) => typeof v.delta !== "number" || stock + v.delta >= 0, {
      path: ["delta"],
      error: message("stockNegative"),
      when: () => true,
    })
    .refine((v) => v.reason !== "ADJUST" || v.note.length > 0, {
      path: ["note"],
      error: message("noteRequired"),
      when: () => true,
    });
}
