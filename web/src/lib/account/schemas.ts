// The account answers of core-api for the profile and the address book (B5 3-1, plan C4
// section 2).
import { z } from "zod";

/** At most this many addresses per account (UC04.2). */
export const ADDRESS_LIMIT = 5;

export const addressSchema = z.object({
  id: z.string(),
  receiver_name: z.string(),
  phone: z.string(),
  province_code: z.string(),
  province_name: z.string(),
  ward_code: z.string(),
  ward_name: z.string(),
  street: z.string(),
  is_default: z.boolean(),
});

/** Default first, then newest (plan C4 section 2). */
export const addressListSchema = z.object({ items: z.array(addressSchema) });

/** A province or a ward (B4 `provinces-wards`), by name. */
export const unitListSchema = z.object({
  items: z.array(z.object({ code: z.string(), name: z.string() })),
});

export type Address = z.infer<typeof addressSchema>;
export type AdminUnit = z.infer<typeof unitListSchema>["items"][number];

/** What an address form sends; `is_default` only when it is asked for. */
export type AddressInput = {
  receiver_name: string;
  phone: string;
  province_code: string;
  ward_code: string;
  street: string;
  is_default?: boolean;
};

export type ProfileInput = { full_name: string; phone: string | null };
