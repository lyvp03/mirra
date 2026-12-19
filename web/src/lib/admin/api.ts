"use client";

// The staff routes of core-api (B5 3-3, 3-4; plan C7) and the queries the admin screens read them
// with. Every call carries the session; core checks the role again (B5 2-6, ADR 0015).
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import type { ApiClient } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useAuth, useSession } from "@/lib/auth/context";
import type { OrderStatus, PaymentMethod, PaymentStatus } from "@/lib/orders/schemas";

import { canRefund, isStaff } from "./forms";
import {
  adminOrderDetailSchema,
  adminOrderPageSchema,
  ledgerPageSchema,
  refundPageSchema,
  refundRowSchema,
  stockPageSchema,
  stockRowSchema,
  type AdjustmentBody,
  type AdminOrderDetail,
  type AdminOrderPage,
  type LedgerPage,
  type OrderAction,
  type RefundPage,
  type RefundRow,
  type RefundStatus,
  type StockPage,
  type StockRow,
} from "./schemas";

const TIMEOUT_MS = 15_000;
/** Lists of the back office are read 20 at a time. */
export const PAGE_SIZE = 20;

export type OrderFilter = {
  status?: OrderStatus;
  paymentStatus?: PaymentStatus;
  paymentMethod?: PaymentMethod;
  from?: string;
  to?: string;
  q?: string;
  page: number;
};
export type StockFilter = { lowStock: boolean; q?: string; category?: string; page: number };
export type LedgerFilter = { variantId?: string; from?: string; to?: string; page: number };

/** The body of each transition (B5 3-3, plan C7). */
export type ActionBody =
  | { action: "confirm"; body: { phone_call_checked?: boolean } }
  | { action: "ship"; body: { tracking_no?: string } }
  | { action: "cancel" | "delivery-failed"; body: { reason: string } }
  | { action: "deliver" | "return"; body: Record<never, never> };

export type AdminApi = {
  /** UC20.1: a page of every order, filtered by status, payment, days and code, phone or e-mail. */
  listOrders(filter: OrderFilter): Promise<AdminOrderPage>;
  getOrder(id: string): Promise<AdminOrderDetail>;
  /** UC20.2–20.5, UC23.1: `POST /admin/orders/{id}/{action}`; answers the order as it is now. */
  transition(id: string, change: ActionBody): Promise<AdminOrderDetail>;
  /** UC23.2: the payments to pay back, or those already paid back. */
  listRefunds(status: RefundStatus, page: number): Promise<RefundPage>;
  /** UC23.2: the money went back by bank transfer; `POST /admin/payments/{id}/refund`. */
  refund(paymentId: string, body: { refund_txn_ref: string; note?: string }): Promise<RefundRow>;
  /** UC19.1 */
  listInventory(filter: StockFilter): Promise<StockPage>;
  /** UC19.2: one ledger row; answers the variant's row as it is now. */
  adjust(body: AdjustmentBody): Promise<StockRow>;
  /** UC19.3 */
  listLedger(filter: LedgerFilter): Promise<LedgerPage>;
};

function query(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "" && value !== false) search.set(key, String(value));
  }
  return search.toString();
}

/** @param client core-api with the session's access token. */
export function createAdminApi(client: ApiClient): AdminApi {
  const signal = () => AbortSignal.timeout(TIMEOUT_MS);
  const order = (id: string) => `/admin/orders/${encodeURIComponent(id)}`;
  return {
    listOrders: ({ status, paymentStatus, paymentMethod, from, to, q, page }) =>
      client.request(
        `/admin/orders?${query({
          status,
          payment_status: paymentStatus,
          payment_method: paymentMethod,
          from,
          to,
          q,
          page,
          page_size: PAGE_SIZE,
        })}`,
        { schema: adminOrderPageSchema, signal: signal() },
      ),
    getOrder: (id) =>
      client.request(order(id), { schema: adminOrderDetailSchema, signal: signal() }),
    transition: (id, { action, body }) =>
      client.request(`${order(id)}/${action}`, {
        method: "POST",
        body,
        schema: adminOrderDetailSchema,
        signal: signal(),
      }),
    listRefunds: (status, page) =>
      client.request(`/admin/refunds?${query({ status, page, page_size: PAGE_SIZE })}`, {
        schema: refundPageSchema,
        signal: signal(),
      }),
    refund: (paymentId, body) =>
      client.request(`/admin/payments/${encodeURIComponent(paymentId)}/refund`, {
        method: "POST",
        body,
        schema: refundRowSchema,
        signal: signal(),
      }),
    listInventory: ({ lowStock, q, category, page }) =>
      client.request(
        `/admin/inventory?${query({ q, category, low_stock: lowStock, page, page_size: PAGE_SIZE })}`,
        { schema: stockPageSchema, signal: signal() },
      ),
    adjust: (body) =>
      client.request("/admin/inventory/adjustments", {
        method: "POST",
        body,
        schema: stockRowSchema,
        signal: signal(),
      }),
    listLedger: ({ variantId, from, to, page }) =>
      client.request(
        `/admin/inventory/ledger?${query({ variant_id: variantId, from, to, page, page_size: PAGE_SIZE })}`,
        { schema: ledgerPageSchema, signal: signal() },
      ),
  };
}

export function useAdminApi(): AdminApi {
  const { coreApi } = useAuth();
  return useMemo(() => createAdminApi(coreApi), [coreApi]);
}

/** Every staff query of this tab. */
export const ADMIN_KEY = ["admin"] as const;
export const adminOrdersKey = (filter: OrderFilter) =>
  [
    ...ADMIN_KEY,
    "orders",
    filter.status ?? "",
    filter.paymentStatus ?? "",
    filter.paymentMethod ?? "",
    filter.from ?? "",
    filter.to ?? "",
    filter.q ?? "",
    filter.page,
  ] as const;
export const adminOrderKey = (id: string) => [...ADMIN_KEY, "order", id] as const;
export const refundsKey = (status: RefundStatus, page: number) =>
  [...ADMIN_KEY, "refunds", status, page] as const;
export const inventoryKey = (filter: StockFilter) =>
  [...ADMIN_KEY, "inventory", filter.lowStock, filter.q ?? "", filter.category ?? "", filter.page] as const;
export const ledgerKey = (filter: LedgerFilter) =>
  [...ADMIN_KEY, "ledger", filter.variantId ?? "", filter.from ?? "", filter.to ?? "", filter.page] as const;

/** A refusal (403, 404, 422) is an answer; only a failure (network, 5xx) is tried again. */
export function retry(count: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status > 0 && error.status < 500) return false;
  return count < 2;
}

/** Nothing is asked before the session is known to be a staff member's. */
function useStaff(): boolean {
  const { user } = useSession();
  return isStaff(user);
}

/** Screen A01. */
export function useAdminOrders(filter: OrderFilter) {
  const api = useAdminApi();
  return useQuery({
    queryKey: adminOrdersKey(filter),
    queryFn: () => api.listOrders(filter),
    enabled: useStaff(),
    retry,
    // Changing the tab, the search or the page keeps the table until the next one arrives.
    placeholderData: keepPreviousData,
  });
}

/** Screen A02. */
export function useAdminOrder(id: string) {
  const api = useAdminApi();
  return useQuery({
    queryKey: adminOrderKey(id),
    queryFn: () => api.getOrder(id),
    enabled: useStaff(),
    retry,
  });
}

export function useRefunds(status: RefundStatus, page: number) {
  const api = useAdminApi();
  const { user } = useSession();
  return useQuery({
    queryKey: refundsKey(status, page),
    queryFn: () => api.listRefunds(status, page),
    enabled: canRefund(user),
    retry,
    placeholderData: keepPreviousData,
  });
}

/** Screen A05. */
export function useInventory(filter: StockFilter) {
  const api = useAdminApi();
  return useQuery({
    queryKey: inventoryKey(filter),
    queryFn: () => api.listInventory(filter),
    enabled: useStaff(),
    retry,
    placeholderData: keepPreviousData,
  });
}

/** Screen A06. */
export function useLedger(filter: LedgerFilter) {
  const api = useAdminApi();
  return useQuery({
    queryKey: ledgerKey(filter),
    queryFn: () => api.listLedger(filter),
    enabled: useStaff(),
    retry,
    placeholderData: keepPreviousData,
  });
}

export type { OrderAction };
