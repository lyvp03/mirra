// The eight order statuses in the five parts of the dashboard's chart (ADR 0052): more parts than
// that are hard to tell apart, and staff read the exact status on the orders screen.
import type { OrderStatus } from "@/lib/orders/schemas";

export const ORDER_GROUPS = ["processing", "shipping", "delivered", "failed", "cancelled"] as const;
export type OrderGroup = (typeof ORDER_GROUPS)[number];

const GROUP_OF: Record<OrderStatus, OrderGroup> = {
  AWAITING_PAYMENT: "processing",
  AWAITING_CONFIRMATION: "processing",
  CONFIRMED: "processing",
  SHIPPING: "shipping",
  DELIVERED: "delivered",
  DELIVERY_FAILED: "failed",
  RETURNED: "failed",
  CANCELLED: "cancelled",
};

/** Orders per part, in the order of an order's life; a status this page does not know yet counts
 * as being processed, so the parts always add up to every order. */
export function groupOrders(byStatus: Record<string, number>): { group: OrderGroup; count: number }[] {
  const counts = new Map<OrderGroup, number>();
  for (const [status, count] of Object.entries(byStatus)) {
    const group = GROUP_OF[status as OrderStatus] ?? "processing";
    counts.set(group, (counts.get(group) ?? 0) + count);
  }
  return ORDER_GROUPS.map((group) => ({ group, count: counts.get(group) ?? 0 }));
}
