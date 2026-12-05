// Orders in the shape of core-api (plan C5 section 2, ADR 0025) for the component tests and the
// browser tests (e2e/orders.spec.ts). Plain data, no imports, like catalog-data.mjs.

/** The variants of the test catalog (catalog-data.mjs): Linh Lan Dress Kem/S (2 left) and Kem/M. */
export const KEM_S = "00000000-0000-4000-8000-000000000101";
export const KEM_M = "00000000-0000-4000-8000-000000000102";

export const PROVINCES = [
  { code: "01", name: "Thành phố Hà Nội" },
  { code: "79", name: "Thành phố Hồ Chí Minh" },
];

export const WARDS = {
  "01": [
    { code: "00001", name: "Phường Hoàng Liệt" },
    { code: "00002", name: "Phường Định Công" },
  ],
  "79": [{ code: "26734", name: "Phường Bến Nghé" }],
};

/** `QuoteLine`: `CartLineOut` of C4 with the quantity asked. */
export function quoteLine(media, change = {}) {
  return {
    variant_id: KEM_M,
    product_id: "00000000-0000-4000-8000-000000000001",
    product_slug: "linh-lan-dress",
    product_name: "Linh Lan Dress",
    color: "Kem",
    size: "M",
    quantity: 1,
    unit_price: 995000,
    original_price: 995000,
    thumbnail_url: `${media}/linh-lan-dress/0-0.svg`,
    in_stock: true,
    available: null,
    purchasable: true,
    ...change,
  };
}

/** The quote of `lines`; the fee follows the ward (18K within 10 km, free from 799K). */
export function quoteOf(lines, wardCode, problems = []) {
  const subtotal = lines.reduce((sum, line) => sum + (line.unit_price ?? 0) * line.quantity, 0);
  const shipping = wardCode
    ? subtotal >= 799000
      ? { fee: 0, distance_km: 4.2, free: true }
      : { fee: 18000, distance_km: 4.2, free: false }
    : null;
  return {
    lines,
    subtotal,
    weight_g: lines.reduce((sum, line) => sum + 350 * line.quantity, 0),
    shipping,
    total: shipping ? subtotal + shipping.fee : null,
    problems,
  };
}

export const ORDER_CODE = "2612030007";

export function placedOrder(change = {}) {
  return {
    order: {
      id: "c0de0000-0000-4000-8000-000000000007",
      code: ORDER_CODE,
      status: "AWAITING_CONFIRMATION",
      subtotal: 995000,
      shipping_fee: 0,
      total: 995000,
      created_at: "2026-12-03T07:20:00Z",
    },
    payment: paymentStarted(),
    order_token: null,
    ...change,
  };
}

/** `PaymentStarted` (ADR 0026): COD answers the nulls; `vietqr` gives the fake gateway's link. */
export function paymentStarted(change = {}) {
  return {
    method: "COD",
    status: "UNPAID",
    amount: 995000,
    qr_code: null,
    checkout_url: null,
    expires_at: null,
    account: null,
    link_error: null,
    ...change,
  };
}

/** The VietQR payload the fake gateway makes for `ORDER_CODE` (an EMVCo string, any text draws). */
export const QR_CODE =
  "00020101021238570010A00000072701270006970422011300000FAKE000" + ORDER_CODE + "0208QRIBFTTA5303704540699500" +
  "05802VN62140810" + ORDER_CODE + "6304ABCD";

/** `PaymentStarted` of a VietQR order whose link was made (plan C6 section 1, the fake gateway). */
export function vietqrStarted(expiresAt, change = {}) {
  return paymentStarted({
    method: "VIETQR",
    qr_code: QR_CODE,
    checkout_url: `http://localhost:3000/dev/payos/${ORDER_CODE}`,
    expires_at: expiresAt,
    account: { bin: "970422", account_number: `FAKE000${ORDER_CODE}`, account_name: "MIRRA FAKE" },
    ...change,
  });
}

/** `PaymentOut` of `GET /orders/{code}/payment` for a VietQR order waiting for its money. */
export function paymentOut(expiresAt, change = {}) {
  return {
    ...vietqrStarted(expiresAt),
    paid_at: null,
    order_status: "AWAITING_PAYMENT",
    deadline_minutes: 15,
    ...change,
  };
}

/** `data` of one `payment.status` frame (B5 6-3). */
export function paymentEvent(change = {}) {
  return {
    status: "UNPAID",
    order_status: "AWAITING_PAYMENT",
    paid_at: null,
    expires_at: null,
    ...change,
  };
}

/** The text of SSE frames, one `payment.status` event each, as `core_api/api/sse.py` writes them. */
export function sseFrames(events) {
  return events.map((event) => `event: payment.status\ndata: ${JSON.stringify(event)}\n\n`).join("");
}

export function orderSummary(media, change = {}) {
  return {
    id: "c0de0000-0000-4000-8000-000000000007",
    code: ORDER_CODE,
    status: "AWAITING_CONFIRMATION",
    created_at: "2026-12-03T07:20:00Z",
    subtotal: 995000,
    total: 995000,
    item_count: 1,
    thumbnail_url: `${media}/linh-lan-dress/0-0.svg`,
    payment: { method: "COD", status: "UNPAID" },
    tracking_no: null,
    ...change,
  };
}

export function orderDetail(media, change = {}) {
  return {
    ...orderSummary(media),
    items: [
      {
        variant_id: KEM_M,
        product_slug: "linh-lan-dress",
        product_name: "Linh Lan Dress",
        color: "Kem",
        size: "M",
        unit_price: 995000,
        quantity: 1,
        thumbnail_url: `${media}/linh-lan-dress/0-0.svg`,
        review: null,
      },
    ],
    shipping_fee: 0,
    receiver_name: "Nguyễn Thu Hà",
    receiver_phone: "0912345678",
    street: "Số 12, ngõ 90 Linh Đàm",
    ward_code: "00001",
    ward_name: "Phường Hoàng Liệt",
    province_name: "Thành phố Hà Nội",
    payment: { method: "COD", status: "UNPAID", amount: 995000, paid_at: null },
    history: [{ status: "AWAITING_CONFIRMATION", created_at: "2026-12-03T07:20:00Z", note: null }],
    can_cancel: true,
    ...change,
  };
}

/** A page of B5 1-3. */
export function orderPage(items, page = 1, pageSize = 10, total = items.length) {
  return { items, page, page_size: pageSize, total };
}
