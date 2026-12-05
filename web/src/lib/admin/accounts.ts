"use client";

// The customer and staff routes of core-api (B5 3-4; UC24, UC25; plan C9 section 2) and the
// queries A08 and A09 read them with. Staff read customers; only an Admin locks them and manages
// staff (D1); core checks the role again (B5 2-6).
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { z } from "zod";

import type { ApiClient } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useAuth, useSession } from "@/lib/auth/context";
import { emailSchema, type ValidationKey } from "@/lib/auth/forms";

import {
  customerDetailSchema,
  customerPageSchema,
  customerRowSchema,
  staffPageSchema,
  staffRowSchema,
  staffRoleSchema,
  STAFF_REFUSALS,
  type CustomerDetail,
  type CustomerPage,
  type CustomerRow,
  type CustomerStatus,
  type InviteBody,
  type StaffPage,
  type StaffPatch,
  type StaffRefusal,
  type StaffRow,
} from "./account-schemas";
import { ADMIN_KEY, PAGE_SIZE, retry } from "./api";
import { isStaff } from "./forms";

const TIMEOUT_MS = 15_000;

export type CustomerFilter = { q?: string; status?: CustomerStatus; page: number };

export type AccountsApi = {
  listCustomers(filter: CustomerFilter): Promise<CustomerPage>;
  getCustomer(id: string): Promise<CustomerDetail>;
  /** UC24.2: the reason is required; sessions and links end (B5 2-1). */
  lockCustomer(id: string, reason: string): Promise<CustomerRow>;
  unlockCustomer(id: string): Promise<CustomerRow>;
  listStaff(page: number): Promise<StaffPage>;
  invite(body: InviteBody): Promise<StaffRow>;
  /** D5: a new 24 h link; older ones stop working. */
  resendInvitation(id: string): Promise<void>;
  updateStaff(id: string, patch: StaffPatch): Promise<StaffRow>;
  lockStaff(id: string, reason?: string): Promise<StaffRow>;
  unlockStaff(id: string): Promise<StaffRow>;
};

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  return search.toString();
}

export function createAccountsApi(client: ApiClient): AccountsApi {
  const signal = () => AbortSignal.timeout(TIMEOUT_MS);
  const customer = (id: string) => `/admin/customers/${encodeURIComponent(id)}`;
  const staff = (id: string) => `/admin/staff/${encodeURIComponent(id)}`;
  return {
    listCustomers: ({ q, status, page }) =>
      client.request(`/admin/customers?${query({ q, status, page, page_size: PAGE_SIZE })}`, {
        schema: customerPageSchema,
        signal: signal(),
      }),
    getCustomer: (id) => client.request(customer(id), { schema: customerDetailSchema, signal: signal() }),
    lockCustomer: (id, reason) =>
      client.request(`${customer(id)}/lock`, {
        method: "POST",
        body: { reason },
        schema: customerRowSchema,
        signal: signal(),
      }),
    unlockCustomer: (id) =>
      client.request(`${customer(id)}/unlock`, {
        method: "POST",
        body: {},
        schema: customerRowSchema,
        signal: signal(),
      }),
    listStaff: (page) =>
      client.request(`/admin/staff?${query({ page, page_size: PAGE_SIZE })}`, {
        schema: staffPageSchema,
        signal: signal(),
      }),
    invite: (body) =>
      client.request("/admin/staff", { method: "POST", body, schema: staffRowSchema, signal: signal() }),
    async resendInvitation(id) {
      // 202 with nothing worth reading.
      await client.request(`${staff(id)}/invitation`, { method: "POST", raw: true, signal: signal() });
    },
    updateStaff: (id, patch) =>
      client.request(staff(id), { method: "PATCH", body: patch, schema: staffRowSchema, signal: signal() }),
    lockStaff: (id, reason) =>
      client.request(`${staff(id)}/lock`, {
        method: "POST",
        body: reason ? { reason } : {},
        schema: staffRowSchema,
        signal: signal(),
      }),
    unlockStaff: (id) =>
      client.request(`${staff(id)}/unlock`, {
        method: "POST",
        body: {},
        schema: staffRowSchema,
        signal: signal(),
      }),
  };
}

export function useAccountsApi(): AccountsApi {
  const { coreApi } = useAuth();
  return useMemo(() => createAccountsApi(coreApi), [coreApi]);
}

export const CUSTOMERS_KEY = [...ADMIN_KEY, "customers"] as const;
export const customersKey = (filter: CustomerFilter) =>
  [...CUSTOMERS_KEY, "list", filter.status ?? "", filter.q ?? "", filter.page] as const;
export const customerKey = (id: string) => [...CUSTOMERS_KEY, "one", id] as const;
export const STAFF_KEY = [...ADMIN_KEY, "staff"] as const;
export const staffKey = (page: number) => [...STAFF_KEY, page] as const;

/** Screen A08: Staff and Admin. */
export function useCustomers(filter: CustomerFilter) {
  const api = useAccountsApi();
  const { user } = useSession();
  return useQuery({
    queryKey: customersKey(filter),
    queryFn: () => api.listCustomers(filter),
    enabled: isStaff(user),
    retry,
    placeholderData: keepPreviousData,
  });
}

export function useCustomer(id: string) {
  const api = useAccountsApi();
  const { user } = useSession();
  return useQuery({ queryKey: customerKey(id), queryFn: () => api.getCustomer(id), enabled: isStaff(user), retry });
}

/** Screen A09: Admin only. */
export function useStaffList(page: number) {
  const api = useAccountsApi();
  const { user } = useSession();
  return useQuery({
    queryKey: staffKey(page),
    queryFn: () => api.listStaff(page),
    enabled: user?.role === "ADMIN",
    retry,
    placeholderData: keepPreviousData,
  });
}

/** `/admin/customers?status=&q=&page=`. */
export function customersHref({ q, status, page }: Partial<CustomerFilter>): string {
  const params = query({ status, q, page: page && page > 1 ? page : undefined });
  return params ? `/admin/customers?${params}` : "/admin/customers";
}

export const customerHref = (id: string) => `/admin/customers/${encodeURIComponent(id)}`;

/** Why core refused a staff change (D4), when it said. */
export function staffRefusal(error: unknown): StaffRefusal | null {
  if (!(error instanceof ApiError) || error.code !== "VALIDATION_ERROR") return null;
  const reason = error.problem.reason;
  return (STAFF_REFUSALS as readonly unknown[]).includes(reason) ? (reason as StaffRefusal) : null;
}

// The rules of core's `InviteCmd` and `StaffPatch` (plan C9 section 2), with the account texts.
const characters = (value: string) => [...value].length;
const message = (key: ValidationKey) => key;
const fullName = z
  .string()
  .trim()
  .min(1, message("fullNameRequired"))
  .refine((value) => characters(value) <= 100, message("fullNameTooLong"));
const phone = z.string().trim().regex(/^(\+?\d{9,14})?$/, message("phoneInvalid"));

export const inviteSchema = z.object({ email: emailSchema, full_name: fullName, phone, role: staffRoleSchema });
export const staffEditSchema = z.object({ full_name: fullName, phone, role: staffRoleSchema });
