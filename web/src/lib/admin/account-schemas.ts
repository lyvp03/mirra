// The account administration answers of core-api (B5 3-4; UC24, UC25) as plan C9 section 2
// fixes them. They mirror `core_api/src/core_api/schemas/accounts.py`.
import { z } from "zod";

import { orderStatusSchema } from "@/lib/orders/schemas";

const vnd = z.int().nonnegative();

const pageOf = <T extends z.ZodType>(item: T) =>
  z.object({ items: z.array(item), page: z.int(), page_size: z.int(), total: z.int() });

/** B4 `users.status`; customers are ACTIVE or LOCKED, staff may also be INVITED. */
export const USER_STATUSES = ["ACTIVE", "LOCKED", "INVITED"] as const;
export const userStatusSchema = z.enum(USER_STATUSES);
export type UserStatus = z.infer<typeof userStatusSchema>;

/** The two tabs of A08. */
export const CUSTOMER_STATUSES = ["ACTIVE", "LOCKED"] as const;
export const customerStatusSchema = z.enum(CUSTOMER_STATUSES);
export type CustomerStatus = z.infer<typeof customerStatusSchema>;

export const customerRowSchema = z.object({
  id: z.string(),
  email: z.string(),
  full_name: z.string(),
  phone: z.string().nullable(),
  status: userStatusSchema,
  locked_reason: z.string().nullable(),
  email_verified: z.boolean(),
  created_at: z.string(),
  order_count: z.int().nonnegative(),
  /** Delivered orders, lines and shipping. */
  total_spent: vnd,
  last_order_at: z.string().nullable(),
});

export const customerPageSchema = pageOf(customerRowSchema);

export const recentOrderSchema = z.object({
  id: z.string(),
  code: z.string(),
  status: orderStatusSchema,
  total: vnd,
  created_at: z.string(),
});

export const customerDetailSchema = customerRowSchema.extend({
  /** The last 10. */
  recent_orders: z.array(recentOrderSchema),
  /** Only the statuses she has orders in. */
  orders_by_status: z.record(z.string(), z.int().nonnegative()),
});

export type CustomerRow = z.infer<typeof customerRowSchema>;
export type CustomerPage = z.infer<typeof customerPageSchema>;
export type CustomerDetail = z.infer<typeof customerDetailSchema>;

export const STAFF_ROLES = ["STAFF", "ADMIN"] as const;
export const staffRoleSchema = z.enum(STAFF_ROLES);
export type StaffRole = z.infer<typeof staffRoleSchema>;

export const staffRowSchema = z.object({
  id: z.string(),
  email: z.string(),
  full_name: z.string(),
  phone: z.string().nullable(),
  role: staffRoleSchema,
  status: userStatusSchema,
  locked_reason: z.string().nullable(),
  created_at: z.string(),
  /** The signed-in Admin: nothing here may lock or demote her (D4). */
  is_self: z.boolean(),
  /** INVITED accounts only; `expired` also when used or revoked. */
  invitation: z.object({ expires_at: z.string(), expired: z.boolean() }).nullable(),
});

export const staffPageSchema = pageOf(staffRowSchema);

export type StaffRow = z.infer<typeof staffRowSchema>;
export type StaffPage = z.infer<typeof staffPageSchema>;

/** `POST /admin/staff` (D3, D6). */
export type InviteBody = { email: string; full_name: string; phone?: string; role: StaffRole };
/** `PATCH /admin/staff/{id}`: fields sent only; a null phone clears it; the e-mail is fixed (D7). */
export type StaffPatch = { full_name?: string; phone?: string | null; role?: StaffRole };

/** `extensions.reason` of a refused staff change (D4). */
export const STAFF_REFUSALS = ["SELF", "LAST_ADMIN"] as const;
export type StaffRefusal = (typeof STAFF_REFUSALS)[number];
