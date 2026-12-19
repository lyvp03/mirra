// A small catalog in the shape of core-api (core_api/schemas/catalog.py) for the tests: the
// component tests and the stand-in core of the browser tests (e2e/stub-core.mjs). Photos are
// drawn on the fly: no file is committed or downloaded. It lives under src/ because the
// container build leaves e2e/ out and still type-checks the tests here.

export const CATEGORIES = [
  { slug: "ao-so-mi-ao-kieu", name: "Áo sơ mi & áo kiểu", slot: "TOP" },
  { slug: "ao-thun-croptop", name: "Áo thun & croptop", slot: "TOP" },
  { slug: "ao-len-cardigan", name: "Áo len & cardigan", slot: "TOP" },
  { slug: "quan", name: "Quần", slot: "BOTTOM" },
  { slug: "chan-vay", name: "Chân váy", slot: "BOTTOM" },
  { slug: "dam-vay-lien", name: "Đầm & váy liền", slot: "ONE_PIECE" },
  { slug: "jumpsuit", name: "Jumpsuit", slot: "ONE_PIECE" },
  { slug: "ao-khoac", name: "Áo khoác", slot: "OTHER" },
  { slug: "giay-dep", name: "Giày dép", slot: "ACCESSORY" },
  { slug: "tui-xach", name: "Túi xách", slot: "ACCESSORY" },
];

export const SETTINGS = {
  "tryon.enabled": true,
  "shipping.free_rules": [
    { min_subtotal: 499000, max_km: 30 },
    { min_subtotal: 799000, max_km: null },
  ],
};

/** `GET /faqs` (ADR 0017): each kind in the order of its questions. */
export const FAQS = [
  ["FAQ", "Làm sao theo dõi đơn đã đặt?", "Bạn dùng link trong email xác nhận đơn hàng."],
  ["FAQ", "Tôi có cần tài khoản để mua hàng không?", "Không. Bạn mua được mà không cần tài khoản."],
  [
    "POLICY",
    "Chính sách đổi trả",
    "Mirra đổi hàng trong 7 ngày.\nSản phẩm cần còn nguyên tem mác.",
  ],
  ["POLICY", "Chính sách vận chuyển", "Phí giao hàng tính theo khoảng cách từ kho."],
].map(([kind, question, answer], index) => ({
  id: `00000000-0000-4000-9000-${String(index + 1).padStart(12, "0")}`,
  kind,
  question,
  answer,
  updated_at: "2026-12-01T00:00:00Z",
}));

/** The browser tests' visitor for whom `GET /faqs` fails. */
export const BROKEN_VISITOR = "198.51.100.99";

const CLOTHES_CHART = {
  name: "Áo & đầm nữ",
  measurements: {
    measures: ["bust", "waist", "hip", "height"],
    rows: [
      { size: "S", bust: "82-85", waist: "62-66", hip: "86-90", height: "150-158", weight_kg: "40-47" },
      { size: "M", bust: "86-89", waist: "67-71", hip: "91-95", height: "155-163", weight_kg: "47-54" },
      { size: "L", bust: "90-94", waist: "72-77", hip: "96-100", height: "158-166", weight_kg: "54-61" },
    ],
  },
};

/** `ReviewOut` of `GET /products/{slug}/reviews`, newest first (plan C9 section 2). */
export const REVIEWS = {
  "may-silk-dress": [
    [5, "Thu H.", "Vải lụa mềm, mặc mát. Mình cao 1m58 mặc S vừa.", "2026-12-04T03:00:00Z"],
    [4, "Minh A.", "Màu đen sang, hơi dài so với mình.", "2026-12-03T03:00:00Z"],
    [5, "Lan P.", null, "2026-12-02T03:00:00Z"],
    [5, "Hà N.", "Giao nhanh 2 ngày, đóng gói đẹp.", "2026-12-01T03:00:00Z"],
    [4, "Mai T.", "Đẹp như ảnh thử đồ.", "2026-11-30T03:00:00Z"],
    [5, "Vy L.", "Lần thứ hai mua ở Mirra, vẫn ưng.", "2026-11-29T03:00:00Z"],
    [4, "Ngọc B.", "Form suông dễ mặc.", "2026-11-28T03:00:00Z"],
  ].map(([rating, author, content, created_at], index) => ({
    rating,
    content,
    created_at,
    author,
    color: "Đen",
    size: ["S", "M", "L"][index % 3],
  })),
};

/** A page of a product's reviews, as core answers it. */
export function reviewPage(slug, page = 1, pageSize = 5, reviews = REVIEWS) {
  const all = reviews[slug] ?? [];
  return {
    items: all.slice((page - 1) * pageSize, page * pageSize),
    page,
    page_size: pageSize,
    total: all.length,
  };
}

const HEX = { Kem: "#efe7da", Đen: "#1a1a1a", "Xanh navy": "#23324d" };

const uuid = (n) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;

/**
 * One product. `stock` maps "colour/size" to a stock count; anything not listed has 10.
 * Photos live under `media`.
 */
function product(media, number, { slug, name, nameVi, category, price, salePrice = null,
  colors = ["Kem"], sizes = ["S", "M", "L"], stock = {}, tryOn = true, chart = CLOTHES_CHART }) {
  const ratings = (REVIEWS[slug] ?? []).map((review) => review.rating);
  const effective = salePrice ?? price;
  let variant = number * 100;
  return {
    id: uuid(number),
    slug,
    name,
    name_vi: nameVi,
    category,
    description: `${nameVi}: chất vải mềm, dáng suông nhẹ, dễ phối khi đi làm và dạo phố.`,
    material: "Lụa pha",
    price,
    sale_price: salePrice,
    try_on_enabled: tryOn,
    // Computed from the visible reviews, one decimal (plan C9 D15).
    rating_avg: ratings.length
      ? Math.round((ratings.reduce((sum, rating) => sum + rating, 0) / ratings.length) * 10) / 10
      : null,
    rating_count: ratings.length,
    // A stable number of sales per product, so the fixtures stay the same between runs.
    sold_count: ((number * 37) % 400) + 12,
    variants: colors.flatMap((color) =>
      sizes.map((size) => {
        const left = stock[`${color}/${size}`] ?? 10;
        return {
          id: uuid(++variant),
          color,
          color_hex: HEX[color],
          size,
          in_stock: left > 0,
          effective_price: effective,
          low_stock: left > 0 && left <= 3 ? left : null,
        };
      }),
    ),
    images: colors.flatMap((color, index) =>
      // The first colour has two photos, the others one.
      Array.from({ length: index === 0 ? 2 : 1 }, (_, position) => ({
        url: `${media}/${slug}/${index}-${position}.svg`,
        color,
        kind: "MODEL",
        position,
      })),
    ),
    size_chart: chart,
  };
}

/** Newest first, as the default order lists them. */
export function buildCatalog(media) {
  const list = [
    {
      slug: "linh-lan-dress", name: "Linh Lan Dress", nameVi: "Đầm Ngắn Linh Lan",
      category: "dam-vay-lien", price: 995000, colors: ["Kem", "Đen", "Xanh navy"],
      stock: { "Kem/S": 2, "Kem/L": 0, "Đen/M": 0, "Xanh navy/S": 0, "Xanh navy/M": 0,
        "Xanh navy/L": 0 },
    },
    {
      slug: "may-silk-dress", name: "May Silk Dress", nameVi: "Đầm Lụa Dài Mây",
      category: "dam-vay-lien", price: 945000, salePrice: 649000, colors: ["Đen"],
    },
    {
      slug: "thu-wool-coat", name: "Thu Wool Coat", nameVi: "Áo Khoác Dạ Thu",
      category: "ao-khoac", price: 1295000, tryOn: false,
    },
    {
      slug: "suong-blouse", name: "Suong Blouse", nameVi: "Áo Kiểu Sương",
      category: "ao-so-mi-ao-kieu", price: 645000, salePrice: 445000,
    },
    {
      slug: "mai-pleated-skirt", name: "Mai Pleated Skirt", nameVi: "Chân Váy Xếp Ly Mai",
      category: "chan-vay", price: 595000, colors: ["Đen"],
    },
    {
      slug: "vy-wide-pants", name: "Vy Wide Pants", nameVi: "Quần Ống Suông Vy",
      category: "quan", price: 595000, salePrice: 425000, colors: ["Xanh navy"],
    },
    {
      slug: "kep-bag", name: "Kep Shoulder Bag", nameVi: "Túi Kẹp Nách Hạt",
      category: "tui-xach", price: 395000, sizes: ["Freesize"], tryOn: false, chart: null,
    },
    {
      slug: "nha-knit", name: "Nha Fine Knit", nameVi: "Áo Len Mỏng Nhã",
      category: "ao-len-cardigan", price: 495000,
    },
    {
      slug: "an-tee", name: "An Tee", nameVi: "Áo Thun Cổ Tròn An",
      category: "ao-thun-croptop", price: 325000,
    },
    // Enough dresses for a second page of the list.
    ...Array.from({ length: 28 }, (_, index) => ({
      slug: `dress-${index + 1}`,
      name: `Dress ${index + 1}`,
      nameVi: `Đầm Công Sở Số ${index + 1}`,
      category: "dam-vay-lien",
      price: 700000 + index * 10000,
      tryOn: false,
    })),
  ];
  return list.map((entry, index) => product(media, index + 1, entry));
}

/** A drawing of a dress in the colour of the variant, 4:5. */
export function drawPhoto(path) {
  const [slug, file = "0-0"] = path.split("/");
  const [color] = file.split("-").map((part) => Number.parseInt(part, 10) || 0);
  const colors = [...slug].reduce((sum, letter) => sum + letter.charCodeAt(0), 0);
  const fill = ["#c9b8a6", "#4a4450", "#7d8aa5"][(colors + color) % 3];
  return (
    '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="500" viewBox="0 0 400 500">' +
    '<rect width="400" height="500" fill="#efedee"/>' +
    `<circle cx="200" cy="90" r="42" fill="${fill}"/>` +
    `<path d="M145 150h110l55 350H90z" fill="${fill}"/></svg>`
  );
}

/** Search words that make the product list fail, to see the error screen. */
export const BROKEN_SEARCH = "may-chu-loi";

const plain = (text) =>
  text
    .toLowerCase()
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .replaceAll("đ", "d");

/** A card is a detail without what only the product page carries. */
function card(product) {
  const rest = { ...product };
  delete rest.size_chart;
  rest.variants = product.variants.map((variant) => {
    const listed = { ...variant };
    delete listed.low_stock;
    return listed;
  });
  return rest;
}

/** `GET /products`, enough of it for the tests; `products` is newest first. */
export function queryProducts(products, params) {
  const list = (name) => params.get(name)?.split(",").filter(Boolean) ?? [];
  const words = plain(params.get("q") ?? "").split(/\s+/).filter(Boolean);
  const categories = list("category");
  const color = params.get("color")?.toLowerCase();
  const size = params.get("size");
  const inStock = params.get("in_stock") === "true";
  const price = (product) => product.sale_price ?? product.price;
  const min = Number(params.get("price_min") ?? 0);
  const max = Number(params.get("price_max") ?? Number.MAX_SAFE_INTEGER);

  const found = products.filter((product) => {
    const text = plain(`${product.name} ${product.name_vi} ${product.description}`);
    return (
      words.every((word) => text.split(/[^a-z0-9]+/).some((part) => part.startsWith(word))) &&
      (!categories.length || categories.includes(product.category)) &&
      product.variants.some(
        (variant) =>
          (!color || variant.color.toLowerCase() === color) &&
          (!size || variant.size === size) &&
          (!inStock || variant.in_stock),
      ) &&
      price(product) >= min &&
      price(product) <= max &&
      (params.get("on_sale") !== "true" || product.sale_price !== null) &&
      (params.get("try_on") !== "true" || product.try_on_enabled)
    );
  });
  const sort = params.get("sort");
  if (sort === "price") found.sort((a, b) => price(a) - price(b));
  if (sort === "-price") found.sort((a, b) => price(b) - price(a));
  const page = Number(params.get("page") ?? 1);
  const pageSize = Number(params.get("page_size") ?? 20);
  return {
    items: found.slice((page - 1) * pageSize, page * pageSize).map(card),
    page,
    page_size: pageSize,
    total: found.length,
  };
}
