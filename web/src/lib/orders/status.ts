// How an order's state is shown (S17, S18, S10): the words are messages (`orders.status`,
// `orders.payment`); the tone picks the tokens of globals.css.
import type { OrderStatus, PaymentStatus } from "./schemas";

export type Tone = "neutral" | "info" | "success" | "warning" | "danger";

export const STATUS_TONE: Record<OrderStatus, Tone> = {
  AWAITING_PAYMENT: "warning",
  AWAITING_CONFIRMATION: "info",
  CONFIRMED: "info",
  SHIPPING: "info",
  DELIVERED: "success",
  DELIVERY_FAILED: "danger",
  RETURNED: "neutral",
  CANCELLED: "neutral",
};

export const PAYMENT_TONE: Record<PaymentStatus, Tone> = {
  UNPAID: "neutral",
  PAID: "success",
  REFUND_REQUIRED: "warning",
  REFUNDED: "info",
};

/** The orders that are still on their way: UC10 1a tells how to cancel them. */
export const OPEN_STATUSES: readonly OrderStatus[] = ["CONFIRMED", "SHIPPING", "DELIVERY_FAILED"];
