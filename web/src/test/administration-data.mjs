// The administration answers of core-api in the shapes of plan C9 section 2 (customers, staff,
// settings, size charts, reports, reviews) for the component tests and the browser tests
// (e2e/admin-c9.spec.ts, e2e/reviews.spec.ts). Plain data, no imports, like admin-data.mjs.

export const CUSTOMER_ID = "5f0c1f0e-0000-4000-8000-000000000001";
export const STAFF_ID = "5f0c1f0e-0000-4000-8000-000000000011";
export const ADMIN_ID = "5f0c1f0e-0000-4000-8000-000000000012";
export const INVITED_ID = "5f0c1f0e-0000-4000-8000-000000000013";
export const ORDER_ID = "c0de0000-0000-4000-8000-000000000007";
export const PRODUCT_ID = "00000000-0000-4000-8000-000000000001";
export const VARIANT_ID = "00000000-0000-4000-8000-000000000102";
export const SIZE_CHART_ID = "5c000000-0000-4000-8000-000000000001";

/** `CustomerRow`: the Customer of the other tests, with two delivered orders. */
export function customerRow(change = {}) {
  return {
    id: CUSTOMER_ID,
    email: "thuha.ng@gmail.com",
    full_name: "Nguyễn Thu Hà",
    phone: "0912345678",
    status: "ACTIVE",
    locked_reason: null,
    email_verified: true,
    created_at: "2026-02-10T03:00:00Z",
    order_count: 3,
    total_spent: 1640000,
    last_order_at: "2026-12-03T07:20:00Z",
    ...change,
  };
}

export function customerDetail(change = {}) {
  return {
    ...customerRow(),
    recent_orders: [
      { id: ORDER_ID, code: "2612030007", status: "DELIVERED", total: 995000, created_at: "2026-12-03T07:20:00Z" },
      {
        id: "c0de0000-0000-4000-8000-000000000006",
        code: "2611280006",
        status: "CANCELLED",
        total: 645000,
        created_at: "2026-11-28T02:00:00Z",
      },
    ],
    orders_by_status: { DELIVERED: 2, CANCELLED: 1 },
    ...change,
  };
}

/** `StaffRow`. */
export function staffRow(change = {}) {
  return {
    id: STAFF_ID,
    email: "staff@mirra.vn",
    full_name: "Trần Thu Trang",
    phone: null,
    role: "STAFF",
    status: "ACTIVE",
    locked_reason: null,
    created_at: "2026-11-01T02:00:00Z",
    is_self: false,
    invitation: null,
    ...change,
  };
}

/** The signed-in Admin, a Staff member and an invited one whose link still works. */
export const STAFF_ROWS = [
  staffRow({ id: ADMIN_ID, email: "admin@mirra.vn", full_name: "Lê Minh Anh", role: "ADMIN", is_self: true }),
  staffRow(),
  staffRow({
    id: INVITED_ID,
    email: "moi@mirra.vn",
    full_name: "Phạm Mai",
    status: "INVITED",
    invitation: { expires_at: "2026-12-06T02:00:00Z", expired: false },
  }),
];

const NUMBER = (minimum, maximum) => ({
  anyOf: [
    { type: "integer", minimum, ...(maximum === undefined ? {} : { maximum }) },
    { type: "number", minimum, ...(maximum === undefined ? {} : { maximum }) },
  ],
});
const DISTANCE = {
  anyOf: [{ minimum: 0, type: "integer" }, { minimum: 0, type: "number" }, { type: "null" }],
  title: "Max Km",
};

/** Some keys of `GET /admin/settings` with the JSON Schemas core's registry gives them. */
export function settingItems() {
  const item = (key, value, defaultValue, schema, change = {}) => ({
    key,
    group: key.split(".")[0],
    value,
    default: defaultValue,
    public: false,
    schema,
    updated_at: null,
    updated_by: null,
    ...change,
  });
  return [
    item("tryon.enabled", true, true, { type: "boolean" }, { public: true }),
    item("tryon.terms_version", "2026-11", "2026-12", { maxLength: 20, pattern: "\\S", type: "string" }, { public: true }),
    item("photo.retention_days", 7, 30, { maximum: 30, minimum: 1, type: "integer" }, {
      public: true,
      updated_at: "2026-12-01T03:00:00Z",
      updated_by: { id: ADMIN_ID, full_name: "Lê Minh Anh" },
    }),
    item("ai.budget_usd_month", 100, 100, NUMBER(0)),
    item("chat.customer_daily_limit", 50, 50, { minimum: 0, type: "integer" }, { public: true }),
    item("shipping.warehouse_location", { lat: 20.975, lng: 105.864 }, { lat: 20.975, lng: 105.864 }, {
      additionalProperties: false,
      properties: { lat: { ...NUMBER(-90, 90), title: "Lat" }, lng: { ...NUMBER(-180, 180), title: "Lng" } },
      required: ["lat", "lng"],
      title: "Location",
      type: "object",
    }),
    item(
      "shipping.tiers",
      [
        { max_km: 10, fee: 18000 },
        { max_km: null, fee: 40000 },
      ],
      [
        { max_km: 10, fee: 18000 },
        { max_km: null, fee: 40000 },
      ],
      {
        $defs: {
          Tier: {
            additionalProperties: false,
            properties: { max_km: DISTANCE, fee: { minimum: 0, title: "Fee", type: "integer" } },
            required: ["max_km", "fee"],
            title: "Tier",
            type: "object",
          },
        },
        items: { $ref: "#/$defs/Tier" },
        minItems: 1,
        type: "array",
      },
    ),
  ];
}

export function sizeChart(change = {}) {
  return {
    id: SIZE_CHART_ID,
    name: "Áo & đầm nữ",
    measurements: {
      measures: ["bust", "waist"],
      rows: [
        { size: "S", bust: "82-85", waist: "62-66", weight_kg: "40-47" },
        { size: "M", bust: "86-89", waist: "67-71", weight_kg: "47-54" },
      ],
    },
    ...change,
  };
}

/** `ReportSummary` of three days, ai-service answering. */
export function reportSummary(change = {}) {
  return {
    from: "2026-12-01",
    to: "2026-12-03",
    revenue: 1640000,
    order_count: 4,
    delivered_count: 2,
    aov: 820000,
    orders_by_status: { DELIVERED: 2, CANCELLED: 1, AWAITING_CONFIRMATION: 1 },
    revenue_by_day: [
      { date: "2026-12-01", revenue: 995000, orders: 2 },
      { date: "2026-12-02", revenue: 0, orders: 1 },
      { date: "2026-12-03", revenue: 645000, orders: 1 },
    ],
    top_products: [
      { product_id: PRODUCT_ID, slug: "linh-lan-dress", product_name: "Linh Lan Dress", quantity: 1, revenue: 995000 },
      {
        product_id: "00000000-0000-4000-8000-000000000004",
        slug: "suong-blouse",
        product_name: "Suong Blouse",
        quantity: 1,
        revenue: 645000,
      },
    ],
    ai: {
      tryon_jobs: [
        { kind: "IMAGE", total: 12, completed: 10, failed: 2, success_rate: 0.8333 },
        { kind: "VIDEO", total: 2, completed: 2, failed: 0, success_rate: 1 },
      ],
      webcam_seconds: 140,
      conversations: [
        { role: "GUEST", count: 5 },
        { role: "CUSTOMER", count: 9 },
      ],
      costs: [
        { feature: "CHAT", units: 40, cost_usd: 1.25 },
        { feature: "TRYON_IMAGE", units: 10, cost_usd: 4.5 },
      ],
      by_day: [
        { date: "2026-12-01", cost_usd: 2 },
        { date: "2026-12-02", cost_usd: 1.75 },
        { date: "2026-12-03", cost_usd: 2 },
      ],
      budget: { spent_usd: 85, cap_usd: 100, ratio: 0.85, warning: true },
    },
    tryon_conversion: { tried: 6, bought: 2, rate: 0.3333 },
    ...change,
  };
}

/** `ReviewOut` on the product page. */
export function review(change = {}) {
  return {
    rating: 5,
    content: "Vải mềm, lên dáng giống ảnh thử đồ.",
    created_at: "2026-12-04T03:00:00Z",
    author: "Thu H.",
    color: "Kem",
    size: "M",
    ...change,
  };
}

/** A page of B5 1-3. */
export function pageOf(items, page = 1, pageSize = 20, total = items.length) {
  return { items, page, page_size: pageSize, total };
}

/** `AdminReview` in the A04 tab. */
export function adminReview(change = {}) {
  return {
    order_id: ORDER_ID,
    order_code: "2612030007",
    variant_id: VARIANT_ID,
    product_id: PRODUCT_ID,
    product_name: "Linh Lan Dress",
    color: "Kem",
    size: "M",
    rating: 4,
    content: "Đẹp, giao nhanh.",
    hidden: false,
    created_at: "2026-12-04T03:00:00Z",
    author: { id: CUSTOMER_ID, full_name: "Nguyễn Thu Hà", email: "thuha.ng@gmail.com" },
    ...change,
  };
}

/** `OrderItemOut.review`. */
export function lineReview(change = {}) {
  return { rating: 4, content: "Đẹp, giao nhanh.", hidden: false, created_at: "2026-12-04T03:00:00Z", ...change };
}
