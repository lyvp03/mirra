// The checkout and order answers of core-api (B5 3-2, 5-1; plan C5 section 2; ADR 0025) and the
// payment shapes of plan C6 (ADR 0026).
import { z } from "zod";

import { cartLineSchema, LINE_MAX, LINES_MAX } from "@/lib/cart/schemas";
import { lineReviewSchema } from "@/lib/reviews/schemas";

const vnd = z.int().nonnegative();

/** The eight states of an order (B4 `orders.status`, B2 8-1), in the order of their life. */
export const ORDER_STATUSES = [
  "AWAITING_PAYMENT",
  "AWAITING_CONFIRMATION",
  "CONFIRMED",
  "SHIPPING",
  "DELIVERED",
  "DELIVERY_FAILED",
  "RETURNED",
  "CANCELLED",
] as const;
export const orderStatusSchema = z.enum(ORDER_STATUSES);
export type OrderStatus = z.infer<typeof orderStatusSchema>;

/** B4 `payments.status`. */
export const PAYMENT_STATUSES = ["UNPAID", "PAID", "REFUND_REQUIRED", "REFUNDED"] as const;
export const paymentStatusSchema = z.enum(PAYMENT_STATUSES);
export type PaymentStatus = z.infer<typeof paymentStatusSchema>;

export const PAYMENT_METHODS = ["COD", "VIETQR"] as const;
export const paymentMethodSchema = z.enum(PAYMENT_METHODS);
export type PaymentMethod = z.infer<typeof paymentMethodSchema>;

/** A cancel reason is stored in `order_status_history.note` (ADR 0025 D7). */
export const CANCEL_REASON_MAX = 255;
export { LINE_MAX, LINES_MAX };

/** What is asked for: a line of the cart, with the quantity wanted. */
export type OrderLineInput = { variant_id: string; quantity: number };

/** `QuoteLine` is `CartLineOut` of C4 with `quantity` as asked (plan C5 section 2). */
export const quoteLineSchema = cartLineSchema;

/** A line that cannot be bought as asked; never a 409 (UC07.1). */
export const quoteProblemSchema = z.object({
  variant_id: z.string(),
  /** `NOT_FOUND`, `PRODUCT_UNAVAILABLE` or `OUT_OF_STOCK`. */
  code: z.string(),
  /** With `OUT_OF_STOCK`: how many can still be bought. */
  available: z.int().nonnegative().nullish(),
});

export const quoteSchema = z.object({
  lines: z.array(quoteLineSchema),
  /** Of the purchasable lines. */
  subtotal: vnd,
  weight_g: z.int().nonnegative(),
  /** `null` until a ward is known: the fee depends on the distance (B1 6-3). */
  shipping: z
    .object({ fee: vnd, distance_km: z.number().nonnegative(), free: z.boolean() })
    .nullable(),
  total: vnd.nullable(),
  problems: z.array(quoteProblemSchema),
});

export type Quote = z.infer<typeof quoteSchema>;
export type QuoteLine = z.infer<typeof quoteLineSchema>;
export type QuoteProblem = z.infer<typeof quoteProblemSchema>;

/** The address as the order keeps it: a snapshot, never an id (ADR 0025 D9). */
export type AddressSnapshot = {
  receiver_name: string;
  receiver_phone: string;
  ward_code: string;
  street: string;
};

/** The body of `POST /orders` (B5 5-1). */
export type PlaceOrderBody = {
  lines: OrderLineInput[];
  address: AddressSnapshot;
  /** A guest's only; a Customer sending one is refused. */
  guest_email?: string;
  payment_method: PaymentMethod;
  /** The total shown; another total answers `PRICE_CHANGED`. */
  expected_total: number;
};

/** The shop's bank account the VietQR transfer goes to (plan C6 section 2). */
export const bankAccountSchema = z.object({
  bin: z.string(),
  account_number: z.string(),
  account_name: z.string(),
});

/**
 * `PaymentStarted` (ADR 0026): the payment of a placed order. For COD, and for a VietQR order
 * whose link could not be made (`link_error`), the link fields are null.
 */
export const paymentStartedSchema = z.object({
  method: paymentMethodSchema,
  status: paymentStatusSchema,
  amount: vnd,
  /** The VietQR payload the browser draws (D6). */
  qr_code: z.string().nullable(),
  /** payOS's own payment page, the fallback for the QR. */
  checkout_url: z.string().nullable(),
  /** `created_at + order.payment_timeout_minutes` (plan C6 rule 4). */
  expires_at: z.string().nullable(),
  account: bankAccountSchema.nullable(),
  /** `PAYMENT_GATEWAY_ERROR` when the link could not be made; the order exists anyway (D3). */
  link_error: z.string().nullable(),
});

/** `PaymentOut` of `GET /orders/{code}/payment`. */
export const paymentOutSchema = paymentStartedSchema.extend({
  paid_at: z.string().nullable(),
  order_status: orderStatusSchema,
  deadline_minutes: z.int().positive(),
});

/** `event: payment.status` of `GET /orders/{code}/payment/stream` (B5 6-3). */
export const paymentEventSchema = z.object({
  status: paymentStatusSchema,
  order_status: orderStatusSchema,
  paid_at: z.string().nullable(),
  expires_at: z.string().nullable(),
});

export type BankAccount = z.infer<typeof bankAccountSchema>;
export type PaymentStarted = z.infer<typeof paymentStartedSchema>;
export type PaymentOut = z.infer<typeof paymentOutSchema>;
export type PaymentEvent = z.infer<typeof paymentEventSchema>;

export const placedOrderSchema = z.object({
  order: z.object({
    id: z.string(),
    code: z.string(),
    status: orderStatusSchema,
    subtotal: vnd,
    shipping_fee: vnd,
    total: vnd,
    created_at: z.string(),
  }),
  payment: paymentStartedSchema,
  /** A guest's key to the order, answered once; `null` for a Customer and on a retry. */
  order_token: z.string().nullable(),
});

export type PlacedOrder = z.infer<typeof placedOrderSchema>;

export const orderSummarySchema = z.object({
  id: z.string(),
  code: z.string(),
  status: orderStatusSchema,
  created_at: z.string(),
  subtotal: vnd,
  total: vnd,
  item_count: z.int().nonnegative(),
  /** Of the first item. */
  thumbnail_url: z.string().nullable(),
  payment: z.object({ method: paymentMethodSchema, status: paymentStatusSchema }),
  tracking_no: z.string().nullable(),
});

/** A page of B5 1-3, newest first. */
export const orderPageSchema = z.object({
  items: z.array(orderSummarySchema),
  page: z.int(),
  page_size: z.int(),
  total: z.int(),
});

export const orderItemSchema = z.object({
  variant_id: z.string(),
  product_slug: z.string(),
  product_name: z.string(),
  color: z.string(),
  size: z.string(),
  /** What one cost when the order was placed. */
  unit_price: vnd,
  quantity: z.int().min(1),
  thumbnail_url: z.string().nullable(),
  /** The buyer's review of this line (plan C9); null until written. */
  review: lineReviewSchema.nullish(),
});

export const orderHistorySchema = z.object({
  status: orderStatusSchema,
  created_at: z.string(),
  /** A cancel reason, a delivery failure's cause. */
  note: z.string().nullable(),
});

export const orderDetailSchema = orderSummarySchema.extend({
  items: z.array(orderItemSchema),
  shipping_fee: vnd,
  receiver_name: z.string(),
  receiver_phone: z.string(),
  street: z.string(),
  ward_code: z.string(),
  ward_name: z.string(),
  province_name: z.string(),
  payment: z.object({
    method: paymentMethodSchema,
    status: paymentStatusSchema,
    amount: vnd,
    paid_at: z.string().nullable(),
  }),
  history: z.array(orderHistorySchema),
  /** The buyer may still cancel (`OrderStateMachine.can`, plan C5 rule 8). */
  can_cancel: z.boolean(),
});

export type OrderSummary = z.infer<typeof orderSummarySchema>;
export type OrderPage = z.infer<typeof orderPageSchema>;
export type OrderItem = z.infer<typeof orderItemSchema>;
export type OrderHistoryRow = z.infer<typeof orderHistorySchema>;
export type OrderDetail = z.infer<typeof orderDetailSchema>;
