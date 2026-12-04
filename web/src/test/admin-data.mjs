// The staff answers of core-api in the shapes of plan C7 for the component tests and the browser
// tests (e2e/admin.spec.ts). Plain data, no imports, like orders-data.mjs.

import { KEM_M, KEM_S, ORDER_CODE, orderDetail, orderSummary } from "./orders-data.mjs";

export const ORDER_ID = "c0de0000-0000-4000-8000-000000000007";
export const PAYMENT_ID = "9a7e0000-0000-4000-8000-000000000007";

export const STAFF_USER = {
  id: "5f0c1f0e-0000-4000-8000-000000000011",
  email: "staff@mirra.vn",
  full_name: "Trần Thu Trang",
  phone: null,
  role: "STAFF",
  email_verified: true,
};

export const ADMIN_USER = {
  ...STAFF_USER,
  id: "5f0c1f0e-0000-4000-8000-000000000012",
  email: "admin@mirra.vn",
  full_name: "Lê Minh Anh",
  role: "ADMIN",
};

/** The staff rows of B6 3-3-1, as core puts them into `actions` for `role`. */
export function staffActions(status, role = "STAFF") {
  const admin = role === "ADMIN";
  switch (status) {
    case "AWAITING_CONFIRMATION":
      return ["confirm", "cancel"];
    case "CONFIRMED":
      return admin ? ["ship", "cancel"] : ["ship"];
    case "SHIPPING":
      return admin ? ["deliver", "delivery-failed", "cancel"] : ["deliver", "delivery-failed"];
    case "DELIVERY_FAILED":
      return ["return"];
    default:
      return [];
  }
}

/** `AdminOrderSummary`: a Customer's COD order waiting to be confirmed. */
export function adminOrderSummary(media, change = {}) {
  return {
    ...orderSummary(media),
    receiver_name: "Nguyễn Thu Hà",
    receiver_phone: "0912345678",
    email: "thuha.ng@gmail.com",
    is_guest: false,
    phone_call_checked: false,
    ...change,
  };
}

export function adminPayment(change = {}) {
  return {
    id: PAYMENT_ID,
    method: "COD",
    status: "UNPAID",
    amount: 995000,
    paid_at: null,
    gateway_ref: null,
    txn_id: null,
    refund_txn_ref: null,
    refunded_at: null,
    ...change,
  };
}

/** `AdminOrderDetail`; `actions` follow the status for `role` unless `change` sets them. */
export function adminOrderDetail(media, change = {}, role = "STAFF") {
  const { payment, history, ...rest } = change;
  const base = orderDetail(media);
  delete base.can_cancel;
  const status = change.status ?? base.status;
  return {
    ...base,
    ...adminOrderSummary(media),
    payment: adminPayment(payment),
    history: history ?? [
      { status: "AWAITING_CONFIRMATION", created_at: "2026-12-03T07:20:00Z", note: null, actor: null },
    ],
    actions: staffActions(status, role),
    ...rest,
  };
}

/** A paid VietQR order cancelled by an Admin: its money has to go back (UC23.2). */
export function refundRow(change = {}) {
  return {
    payment_id: PAYMENT_ID,
    order_id: ORDER_ID,
    order_code: ORDER_CODE,
    method: "VIETQR",
    status: "REFUND_REQUIRED",
    amount: 995000,
    paid_at: "2026-12-03T07:22:00Z",
    email: "thuha.ng@gmail.com",
    receiver_name: "Nguyễn Thu Hà",
    order_status: "CANCELLED",
    refund_txn_ref: null,
    refunded_at: null,
    ...change,
  };
}

/** `StockRow`: Linh Lan Dress Kem/S with 2 left, under the threshold of 3. */
export function stockRow(change = {}) {
  return {
    variant_id: KEM_S,
    sku: "MR-D2611-KEM-S",
    product_name: "Linh Lan Dress",
    color: "Kem",
    size: "S",
    stock: 2,
    product_id: "00000000-0000-4000-8000-000000000001",
    product_slug: "linh-lan-dress",
    low_stock: true,
    product_status: "PUBLISHED",
    ...change,
  };
}

export const STOCK_ROWS = [
  stockRow(),
  stockRow({ variant_id: KEM_M, sku: "MR-D2611-KEM-M", size: "M", stock: 14, low_stock: false }),
];

export function ledgerRow(change = {}) {
  return {
    id: "1ed9e000-0000-4000-8000-000000000001",
    created_at: "2026-12-03T07:20:00Z",
    variant_id: KEM_S,
    sku: "MR-D2611-KEM-S",
    delta: -1,
    reason: "ORDER_PLACED",
    order_id: ORDER_ID,
    order_code: ORDER_CODE,
    actor: null,
    note: null,
    ...change,
  };
}

/** A page of B5 1-3. */
export function pageOf(items, page = 1, pageSize = 20, total = items.length) {
  return { items, page, page_size: pageSize, total };
}
