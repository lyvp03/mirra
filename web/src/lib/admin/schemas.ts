// The staff answers of core-api (B5 3-3, 3-4) as plan C7 (docs/plans/c7-staff-operations.md,
// ADR 0027) fixes them.
import { z } from "zod";

import {
  orderDetailSchema,
  orderStatusSchema,
  orderSummarySchema,
  paymentMethodSchema,
  paymentStatusSchema,
} from "@/lib/orders/schemas";

const vnd = z.int().nonnegative();

/** A page of B5 1-3. */
const pageOf = <T extends z.ZodType>(item: T) =>
  z.object({ items: z.array(item), page: z.int(), page_size: z.int(), total: z.int() });

/** `AdminOrderSummary`: the buyer's summary plus who ordered and the BR13 flag. */
export const adminOrderSummarySchema = orderSummarySchema.extend({
  receiver_name: z.string(),
  receiver_phone: z.string(),
  email: z.string(),
  /** No account: the e-mail is the one typed at checkout. */
  is_guest: z.boolean(),
  phone_call_checked: z.boolean(),
});

export const adminOrderPageSchema = pageOf(adminOrderSummarySchema);

/** The payment as the staff see it; `id` is what `POST /admin/payments/{id}/refund` takes. */
export const adminPaymentSchema = z.object({
  id: z.string(),
  method: paymentMethodSchema,
  status: paymentStatusSchema,
  amount: vnd,
  paid_at: z.string().nullable(),
  /** payOS's reference of the payment link (plan C6). */
  gateway_ref: z.string().nullish(),
  /** The bank transaction that paid. */
  txn_id: z.string().nullish(),
  /** The bank transaction that paid back (UC23.2). */
  refund_txn_ref: z.string().nullish(),
  refunded_at: z.string().nullish(),
});

/** Who took a step; `null` for the buyer, the system and the gateway. */
export const actorSchema = z.object({
  id: z.string(),
  full_name: z.string(),
  role: z.string(),
});

export const adminHistorySchema = z.object({
  status: orderStatusSchema,
  created_at: z.string(),
  note: z.string().nullable(),
  actor: actorSchema.nullish(),
});

/** The six staff transitions of B5 3-3, named as their paths. */
export const ORDER_ACTIONS = [
  "confirm",
  "ship",
  "deliver",
  "delivery-failed",
  "return",
  "cancel",
] as const;
export type OrderAction = (typeof ORDER_ACTIONS)[number];

export const isOrderAction = (value: string): value is OrderAction =>
  (ORDER_ACTIONS as readonly string[]).includes(value);

/**
 * `AdminOrderDetail`. `actions` are the transitions this user may take now, decided by core
 * (B6 3-3-1): the buttons are drawn from it, never from a table of our own.
 */
export const adminOrderDetailSchema = adminOrderSummarySchema
  .extend(orderDetailSchema.omit({ payment: true, history: true, can_cancel: true }).shape)
  .extend({
    payment: adminPaymentSchema,
    history: z.array(adminHistorySchema),
    actions: z.array(z.string()),
  });

export type AdminOrderSummary = z.infer<typeof adminOrderSummarySchema>;
export type AdminOrderPage = z.infer<typeof adminOrderPageSchema>;
export type AdminPayment = z.infer<typeof adminPaymentSchema>;
export type AdminHistoryRow = z.infer<typeof adminHistorySchema>;
export type AdminOrderDetail = z.infer<typeof adminOrderDetailSchema>;

/** One payment of `GET /admin/refunds` and the answer of `POST /admin/payments/{id}/refund`. */
export const refundRowSchema = z.object({
  payment_id: z.string(),
  order_id: z.string(),
  order_code: z.string(),
  method: paymentMethodSchema,
  status: paymentStatusSchema,
  amount: vnd,
  paid_at: z.string().nullable(),
  email: z.string(),
  receiver_name: z.string(),
  order_status: orderStatusSchema,
  refund_txn_ref: z.string().nullable(),
  refunded_at: z.string().nullable(),
});

export const refundPageSchema = pageOf(refundRowSchema);

/** The two tabs of the refunds screen. */
export const REFUND_STATUSES = ["REFUND_REQUIRED", "REFUNDED"] as const;
export const refundStatusSchema = z.enum(REFUND_STATUSES);
export type RefundStatus = z.infer<typeof refundStatusSchema>;

export type RefundRow = z.infer<typeof refundRowSchema>;
export type RefundPage = z.infer<typeof refundPageSchema>;

/** One variant of `GET /admin/inventory` and the answer of an adjustment. */
export const stockRowSchema = z.object({
  variant_id: z.string(),
  sku: z.string(),
  product_name: z.string(),
  color: z.string(),
  size: z.string(),
  stock: z.int().nonnegative(),
  product_id: z.string(),
  product_slug: z.string(),
  /** At or under `inventory.low_stock_threshold` (B5 7-2), judged by core. */
  low_stock: z.boolean(),
  product_status: z.string(),
});

export const stockPageSchema = pageOf(stockRowSchema);

export type StockRow = z.infer<typeof stockRowSchema>;
export type StockPage = z.infer<typeof stockPageSchema>;

/** The reasons a person may write into the ledger (B4 4.15); the others are the system's. */
export const ADJUST_REASONS = ["RECEIVE", "ADJUST"] as const;
export const adjustReasonSchema = z.enum(ADJUST_REASONS);
export type AdjustReason = z.infer<typeof adjustReasonSchema>;

/** The body of `POST /admin/inventory/adjustments` (B5 3-3). */
export type AdjustmentBody = {
  variant_id: string;
  delta: number;
  reason: AdjustReason;
  note: string | null;
};

/** One row of `GET /admin/inventory/ledger` (UC19.3). */
export const ledgerRowSchema = z.object({
  id: z.string(),
  created_at: z.string(),
  variant_id: z.string(),
  sku: z.string(),
  delta: z.int(),
  reason: z.string(),
  order_id: z.string().nullable(),
  order_code: z.string().nullable(),
  actor: actorSchema.omit({ role: true }).nullable(),
  note: z.string().nullable(),
});

export const ledgerPageSchema = pageOf(ledgerRowSchema);

export type LedgerRow = z.infer<typeof ledgerRowSchema>;
export type LedgerPage = z.infer<typeof ledgerPageSchema>;
