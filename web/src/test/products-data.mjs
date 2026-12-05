// The product, promotion, FAQ and draft answers in the shapes of plan C8 section 2 for the
// component tests and the browser tests (e2e/admin-products.spec.ts). Plain data, no imports.

export const PRODUCT_ID = "b0d10000-0000-4000-8000-000000000001";
export const VARIANT_S = "7a110000-0000-4000-8000-000000000001";
export const VARIANT_M = "7a110000-0000-4000-8000-000000000002";
export const IMAGE_1 = "1ae90000-0000-4000-8000-000000000001";
export const IMAGE_2 = "1ae90000-0000-4000-8000-000000000002";
export const PROMOTION_ACTIVE = "960e0000-0000-4000-8000-000000000001";
export const PROMOTION_ENDED = "960e0000-0000-4000-8000-000000000002";
export const SIZE_CHART = "5c4a0000-0000-4000-8000-000000000001";

export const DRESSES = { slug: "dam-vay-lien", name: "Đầm & váy liền", slot: "ONE_PIECE" };
export const BAGS = { slug: "tui-xach", name: "Túi xách", slot: "ACCESSORY" };

export const SIZE_CHARTS = [{ id: SIZE_CHART, name: "Đầm nữ" }];

/** `AdminProductRow`: a hidden dress without a price, as just created. */
export function adminProductRow(media, change = {}) {
  return {
    id: PRODUCT_ID,
    slug: "linen-shirt-dress",
    name: "Linen Shirt Dress",
    name_vi: "Đầm sơ mi linen",
    category: DRESSES,
    status: "HIDDEN",
    price: null,
    sale_price: null,
    try_on_enabled: false,
    ai_generated: false,
    variant_count: 0,
    stock_total: 0,
    thumbnail_url: null,
    updated_at: "2026-12-04T03:00:00Z",
    ...change,
  };
}

export function adminVariant(change = {}) {
  return {
    id: VARIANT_S,
    sku: "MR031-C1-S",
    color: "Kem",
    color_hex: "#f3e9d2",
    size: "S",
    weight_gram: 350,
    stock: 4,
    has_history: false,
    ...change,
  };
}

export function adminImage(media, change = {}) {
  return {
    id: IMAGE_1,
    url: `${media}/uploads/${PRODUCT_ID}/a.webp`,
    color: "Kem",
    kind: "MODEL",
    position: 0,
    is_tryon_reference: true,
    ...change,
  };
}

/** `AdminProduct`: a new hidden dress with nothing yet. */
export function adminProduct(media, change = {}) {
  return {
    ...adminProductRow(media),
    description: "Đầm sơ mi dáng suông, cổ đức, chất linen mát.",
    material: "Linen",
    size_chart: null,
    variants: [],
    images: [],
    colours: [],
    publish_missing: ["PRICE", "VARIANT", "IMAGE"],
    can_delete: true,
    ...change,
  };
}

/** The same dress with two Kem variants (S sold once) and a photo, still without a price. */
export function stockedProduct(media, change = {}) {
  return adminProduct(media, {
    variant_count: 2,
    stock_total: 9,
    thumbnail_url: `${media}/uploads/${PRODUCT_ID}/a.webp`,
    variants: [
      adminVariant({ has_history: true }),
      adminVariant({ id: VARIANT_M, sku: "MR031-C1-M", size: "M", stock: 5 }),
    ],
    images: [adminImage(media)],
    colours: [{ color: "Kem", color_hex: "#f3e9d2", has_reference: true }],
    publish_missing: ["PRICE"],
    can_delete: false,
    ...change,
  });
}

export function promotion(change = {}) {
  return {
    id: PROMOTION_ACTIVE,
    product_id: PRODUCT_ID,
    sale_price: 590000,
    starts_at: "2026-12-01T01:00:00Z",
    ends_at: "2026-12-10T17:00:00Z",
    state: "ACTIVE",
    ...change,
  };
}

export const ENDED_PROMOTION = {
  id: PROMOTION_ENDED,
  product_id: PRODUCT_ID,
  sale_price: 550000,
  starts_at: "2026-11-01T01:00:00Z",
  ends_at: "2026-11-11T17:00:00Z",
  state: "ENDED",
};

/** The answer of `POST /ai/v1/product-drafts` (B5 4-1, ADR 0028 D12). */
export const DRAFT = {
  name: "Linen Shirt Dress",
  name_vi: "Đầm sơ mi linen dáng suông",
  description: "Đầm sơ mi linen dáng suông, cổ đức, hàng cúc trước.",
  material: null,
  suggested_category: { slug: "dam-vay-lien", name: "Đầm & váy liền" },
  colors: ["Kem", "Xanh rêu"],
  tags: ["linen", "công sở"],
  ai_generated: true,
};

export const FAQ_ID = "fa900000-0000-4000-8000-000000000001";

export function adminFaq(change = {}) {
  return {
    id: FAQ_ID,
    kind: "FAQ",
    question: "Bao lâu thì nhận được hàng?",
    answer: "Nội thành 1–2 ngày, tỉnh khác 3–5 ngày.",
    updated_at: "2026-12-01T02:00:00Z",
    active: true,
    ...change,
  };
}
