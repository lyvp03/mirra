"use client";

// The checkout and order routes of core-api (B5 3-2, 5-1; plan C5 section 2) and the queries the
// screens read them with.
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import type { ApiClient } from "@/lib/api/client";
import { useAuth, useSession } from "@/lib/auth/context";

import {
  orderDetailSchema,
  orderPageSchema,
  placedOrderSchema,
  quoteSchema,
  type OrderDetail,
  type OrderLineInput,
  type OrderPage,
  type OrderStatus,
  type PlacedOrder,
  type PlaceOrderBody,
  type Quote,
} from "./schemas";

const TIMEOUT_MS = 15_000;
/** Placing an order locks stock rows and sends an e-mail job: it may take longer. */
const PLACE_TIMEOUT_MS = 30_000;

export type OrdersApi = {
  /** Prices, stock and the fee of `lines` as of now; the fee only with a ward (UC07.1). */
  quote(lines: OrderLineInput[], wardCode?: string): Promise<Quote>;
  /** `POST /orders`; the same key for the same body makes a retry safe (B5 1-5). */
  placeOrder(body: PlaceOrderBody, idempotencyKey: string): Promise<PlacedOrder>;
  /** A Customer's orders, newest first (UC09). */
  listOrders(filter: { status?: OrderStatus; page: number }): Promise<OrderPage>;
  /** A guest sends the token of the e-mail link (B5 2-3); a Customer the session. */
  getOrder(code: string, orderToken?: string | null): Promise<OrderDetail>;
  /** UC10; answers nothing, the detail is read again. */
  cancelOrder(code: string, reason: string, orderToken?: string | null): Promise<void>;
  /** UC09 1a: a new link by e-mail, when the e-mail matches (ADR 0025 D2). Always 202. */
  requestTrackingLink(code: string, email: string): Promise<void>;
};

const tokenHeader = (orderToken?: string | null): Record<string, string> =>
  orderToken ? { "X-Order-Token": orderToken } : {};

/** @param client core-api with the session's access token (guests have none). */
export function createOrdersApi(client: ApiClient): OrdersApi {
  const signal = (ms = TIMEOUT_MS) => AbortSignal.timeout(ms);
  const order = (code: string) => `/orders/${encodeURIComponent(code)}`;
  return {
    quote: (lines, wardCode) =>
      client.request("/checkout/quote", {
        method: "POST",
        body: { lines, ...(wardCode ? { ward_code: wardCode } : {}) },
        schema: quoteSchema,
        signal: signal(),
      }),
    placeOrder: (body, idempotencyKey) =>
      client.request("/orders", {
        method: "POST",
        body,
        headers: { "Idempotency-Key": idempotencyKey },
        schema: placedOrderSchema,
        signal: signal(PLACE_TIMEOUT_MS),
      }),
    listOrders: ({ status, page }) => {
      const query = new URLSearchParams({ page: String(page) });
      if (status) query.set("status", status);
      return client.request(`/orders?${query}`, { schema: orderPageSchema, signal: signal() });
    },
    getOrder: (code, orderToken) =>
      client.request(order(code), {
        headers: tokenHeader(orderToken),
        schema: orderDetailSchema,
        signal: signal(),
      }),
    cancelOrder: (code, reason, orderToken) =>
      client.request(`${order(code)}/cancel`, {
        method: "POST",
        body: { reason },
        headers: tokenHeader(orderToken),
        signal: signal(),
      }),
    async requestTrackingLink(code, email) {
      // 202 with no body worth reading.
      await client.request(`${order(code)}/tracking-link`, {
        method: "POST",
        body: { email },
        raw: true,
        signal: signal(),
      });
    },
  };
}

export function useOrdersApi(): OrdersApi {
  const { coreApi } = useAuth();
  return useMemo(() => createOrdersApi(coreApi), [coreApi]);
}

/** Every order query of this tab. */
export const ORDERS_KEY = ["orders"] as const;
export const QUOTE_KEY = ["checkout", "quote"] as const;

export const orderListKey = (user: string, status: OrderStatus | undefined, page: number) =>
  [...ORDERS_KEY, "list", user, status ?? "", page] as const;
export const orderKey = (code: string) => [...ORDERS_KEY, "detail", code] as const;

/** The options of the quote of exactly these lines and ward, shared by the form and its submit. */
export function quoteQuery(api: OrdersApi, lines: OrderLineInput[], wardCode: string | null) {
  return {
    queryKey: [
      ...QUOTE_KEY,
      lines.map((line) => `${line.variant_id}:${line.quantity}`),
      wardCode ?? "",
    ] as const,
    queryFn: () => api.quote(lines, wardCode ?? undefined),
  };
}

/** Screen S17: a page of the signed-in Customer's orders. */
export function useOrderList(status: OrderStatus | undefined, page: number) {
  const api = useOrdersApi();
  const { user } = useSession();
  const customer = user?.role === "CUSTOMER" ? user.id : null;
  return useQuery({
    queryKey: orderListKey(customer ?? "", status, page),
    queryFn: () => api.listOrders({ status, page }),
    enabled: customer !== null,
    // Changing the tab or the page keeps the list on the screen until the next one.
    placeholderData: keepPreviousData,
  });
}

/**
 * Screens S18 and S10: one order. `orderToken` is a guest's; `null` asks with the session only
 * and `undefined` waits (the token is still being read).
 */
export function useOrder(code: string, orderToken: string | null | undefined) {
  const api = useOrdersApi();
  return useQuery({
    queryKey: [...orderKey(code), orderToken ?? ""] as const,
    queryFn: () => api.getOrder(code, orderToken),
    enabled: orderToken !== undefined,
    // Not found and an expired token are answers, not glitches.
    retry: false,
  });
}
