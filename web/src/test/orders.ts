// The orders of the browser tests, checked against the contract, for the component tests.
import {
  orderDetailSchema,
  orderSummarySchema,
  placedOrderSchema,
  quoteLineSchema,
  quoteSchema,
  type OrderDetail,
  type OrderSummary,
  type PlacedOrder,
  type Quote,
  type QuoteLine,
  type QuoteProblem,
} from "@/lib/orders/schemas";

import * as data from "./orders-data.mjs";

const MEDIA = "http://media.test";

export { KEM_M, KEM_S, ORDER_CODE, PROVINCES, WARDS } from "./orders-data.mjs";

export const quoteLine = (change: Partial<QuoteLine> = {}): QuoteLine =>
  quoteLineSchema.parse(data.quoteLine(MEDIA, change));

export const quoteOf = (
  lines: QuoteLine[],
  wardCode: string | null,
  problems: QuoteProblem[] = [],
): Quote => quoteSchema.parse(data.quoteOf(lines, wardCode, problems));

export const placedOrder = (change: Partial<PlacedOrder> = {}): PlacedOrder =>
  placedOrderSchema.parse(data.placedOrder(change));

export const orderSummary = (change: Partial<OrderSummary> = {}): OrderSummary =>
  orderSummarySchema.parse(data.orderSummary(MEDIA, change));

export const orderDetail = (change: Partial<OrderDetail> = {}): OrderDetail =>
  orderDetailSchema.parse(data.orderDetail(MEDIA, change));

export const orderPage = data.orderPage;

/** The province and ward routes the address fields read. */
export const UNIT_ROUTES = {
  "GET /provinces": () =>
    new Response(JSON.stringify({ items: data.PROVINCES }), { status: 200 }),
  "GET /provinces/01/wards": () =>
    new Response(JSON.stringify({ items: data.WARDS["01"] }), { status: 200 }),
  "GET /provinces/79/wards": () =>
    new Response(JSON.stringify({ items: data.WARDS["79"] }), { status: 200 }),
};
