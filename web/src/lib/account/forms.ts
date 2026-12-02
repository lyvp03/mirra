/**
 * What the profile and address forms check before sending. The rules repeat core-api's
 * (registration rules of C1 for the profile, plan C4 section 2 for addresses), which stays the
 * judge. Messages are keys: of `auth.validation` for the profile and the password, of
 * `addresses.validation` for an address.
 */
import { z } from "zod";

import type { ValidationKey } from "@/lib/auth/forms";

import type en from "../../../messages/en.json";

export type AddressValidationKey = keyof typeof en.addresses.validation;

const NAME_MAX = 100;
const STREET_MAX = 255;
const PASSWORD_MIN = 8;
const PASSWORD_MAX = 128;
const PHONE = /^\+?\d{9,14}$/;

// core-api counts characters (code points), not the UTF-16 units of `String.length`.
const characters = (value: string) => [...value].length;
const auth = (key: ValidationKey) => key;
const address = (key: AddressValidationKey) => key;

export const profileSchema = z.object({
  full_name: z
    .string()
    .trim()
    .min(1, auth("fullNameRequired"))
    .refine((value) => characters(value) <= NAME_MAX, auth("fullNameTooLong")),
  // An empty phone clears it.
  phone: z
    .string()
    .trim()
    .refine((value) => value === "" || PHONE.test(value), auth("phoneInvalid"))
    .transform((value) => value || null),
});

export const passwordChangeSchema = z
  .object({
    // No minimum: the rule for new passwords must not tell anything about the current one.
    current_password: z
      .string()
      .min(1, auth("passwordRequired"))
      .refine((value) => characters(value) <= PASSWORD_MAX, auth("passwordTooLong")),
    new_password: z
      .string()
      .refine((value) => characters(value) >= PASSWORD_MIN, auth("passwordTooShort"))
      .refine((value) => characters(value) <= PASSWORD_MAX, auth("passwordTooLong")),
    confirm_password: z.string(),
  })
  .refine((values) => values.new_password === values.confirm_password, {
    path: ["confirm_password"],
    error: auth("passwordMismatch"),
    when: () => true,
  });

export const addressFormSchema = z.object({
  receiver_name: z
    .string()
    .trim()
    .min(1, address("receiverRequired"))
    .refine((value) => characters(value) <= NAME_MAX, address("receiverTooLong")),
  phone: z
    .string()
    .trim()
    .min(1, address("phoneRequired"))
    .regex(PHONE, address("phoneInvalid")),
  province_code: z.string().min(1, address("provinceRequired")),
  ward_code: z.string().min(1, address("wardRequired")),
  street: z
    .string()
    .trim()
    .min(1, address("streetRequired"))
    .refine((value) => characters(value) <= STREET_MAX, address("streetTooLong")),
  is_default: z.boolean(),
});

export type AddressFormValues = z.input<typeof addressFormSchema>;

/** A name without accents or case, so "hoang liet" finds "Phường Hoàng Liệt". */
export function plain(text: string): string {
  return text
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replace(/[đĐ]/g, "d")
    .toLocaleLowerCase("vi")
    .trim();
}

/** The units whose name holds every word of `query`. */
export function searchUnits<T extends { name: string }>(units: T[], query: string): T[] {
  const words = plain(query).split(/\s+/).filter(Boolean);
  if (!words.length) return units;
  return units.filter((unit) => {
    const name = plain(unit.name);
    return words.every((word) => name.includes(word));
  });
}

/** "Số 12, ngõ 90 Linh Đàm, Phường Hoàng Liệt, Hà Nội" */
export function addressLine(item: { street: string; ward_name: string; province_name: string }) {
  return [item.street, item.ward_name, item.province_name].join(", ");
}
