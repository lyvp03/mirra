// B9 load: a guest's cart and COD checkout (writes), about 15 VUs (UC06, UC07).
//
// A guest's cart lives in the browser (UC06), so "adding to the cart" is what the web does for
// it: read the product again to price the line, then quote the cart (no ward, then with the
// ward), then place the order with an Idempotency-Key (B5 1-5, D12). Every tenth order is sent
// twice with the same key: the second answer must be the same order, not a new one.
//
// No overselling, by construction: setup() keeps only variants whose stock is above the low-stock
// threshold (`low_stock` is null while in stock, ADR 0016), so each has at least THRESHOLD + 1
// units. Every iteration takes one unit of the next variant of that pool (a test-wide iteration
// number, so no two VUs share a slot), and a variant is used at most ORDERS_PER_VARIANT times
// (default: THRESHOLD), which leaves at least one unit. teardown() reads the variants again and
// checks that none of them sold out. A refused order (OUT_OF_STOCK) is counted, never retried.
//
// Every order placed is a real COD order in that database: run it on staging (wiped before
// going live) or a dev database, never on production. The order count is the `orders_placed`
// counter of the summary.
//
//   k6 run load/cart_checkout.js                                 # 15 VUs for DURATION (3m)
//   k6 run -e VUS=1 -e ITERATIONS=2 load/cart_checkout.js        # two orders
//
// Env: BASE_URL (or CORE_URL), VUS/DURATION/ITERATIONS, TARGET_VUS (15), THRESHOLD (3, setting
// inventory.low_stock_threshold), ORDERS_PER_VARIANT, POOL_SIZE (2000), PROVINCE (01),
// WARD_CODE, GUEST_EMAIL_DOMAIN (example.com), REPLAY_EVERY (10), THINK_SECONDS (1).
import { check, sleep } from 'k6';
import exec from 'k6/execution';
import { Counter, Trend } from 'k6/metrics';

import { allProducts, productDetail } from './lib/catalog.js';
import { CORE_URL, scenario, thresholds, THINK_SECONDS } from './lib/config.js';
import { get, json, post, uuid4 } from './lib/http.js';

const THRESHOLD = Number(__ENV.THRESHOLD || 3);
const ORDERS_PER_VARIANT = Math.min(Number(__ENV.ORDERS_PER_VARIANT || THRESHOLD), THRESHOLD);
const POOL_SIZE = Number(__ENV.POOL_SIZE || 2000);
const PROVINCE = __ENV.PROVINCE || '01';
const EMAIL_DOMAIN = __ENV.GUEST_EMAIL_DOMAIN || 'example.com';
const REPLAY_EVERY = Number(__ENV.REPLAY_EVERY || 10);

const placed = new Counter('orders_placed');
const replayed = new Counter('orders_replayed');
const refused = new Counter('orders_refused_stock');
const quoteProblems = new Counter('quote_problems');
const poolSpent = new Counter('pool_spent');
const checkoutTime = new Trend('checkout_duration', true);

export const options = {
  scenarios: scenario('checkout', {
    executor: 'constant-vus',
    vus: Number(__ENV.TARGET_VUS || 15),
    duration: __ENV.DURATION || '3m',
  }),
  thresholds: thresholds(
    {
      'GET /products/[slug]': 'read',
      'POST /checkout/quote': 'write',
      'POST /orders': 'write',
    },
    { orders_refused_stock: ['count==0'] },
  ),
  setupTimeout: '5m',
  teardownTimeout: '5m',
};

export function setup() {
  const pool = [];
  for (const card of allProducts(CORE_URL, 'in_stock=true')) {
    if (pool.length >= POOL_SIZE) break;
    const detail = productDetail(CORE_URL, card.slug);
    if (!detail) continue;
    for (const variant of detail.variants) {
      if (variant.in_stock && variant.low_stock === null && pool.length < POOL_SIZE) {
        pool.push({ slug: detail.slug, variant_id: variant.id });
      }
    }
  }
  if (pool.length === 0) throw new Error('No variant has stock above the threshold');
  let ward = __ENV.WARD_CODE;
  if (!ward) {
    const res = get(`${CORE_URL}/provinces/${PROVINCE}/wards`, 'GET /provinces/wards', 'setup');
    ward = res.json('items')[0].code;
  }
  const capacity = pool.length * ORDERS_PER_VARIANT;
  console.log(`pool: ${pool.length} variants, at most ${capacity} orders (${ORDERS_PER_VARIANT} each)`);
  return { pool, ward, capacity };
}

function quote(lines, ward) {
  const body = ward ? { lines, ward_code: ward } : { lines };
  const res = post(`${CORE_URL}/checkout/quote`, body, 'POST /checkout/quote');
  check(res, { 'quote 200': (r) => r.status === 200 });
  return res.status === 200 ? json(res) : null;
}

export default function (data) {
  const n = exec.scenario.iterationInTest;
  if (n >= data.capacity) {
    poolSpent.add(1); // every slot used: stop buying rather than drain the stock
    sleep(THINK_SECONDS);
    return;
  }
  const slot = data.pool[n % data.pool.length];
  const started = Date.now();

  // The browser prices the guest's cart from the product (UC06).
  const detail = get(`${CORE_URL}/products/${encodeURIComponent(slot.slug)}`, 'GET /products/[slug]');
  check(detail, { 'product 200': (r) => r.status === 200 });
  sleep(THINK_SECONDS * Math.random());

  const lines = [{ variant_id: slot.variant_id, quantity: 1 }];
  const bare = quote(lines, null);
  const priced = quote(lines, data.ward);
  if (!bare || !priced) return;
  if (priced.problems.length > 0 || priced.total === null) {
    quoteProblems.add(1);
    return;
  }
  sleep(THINK_SECONDS * Math.random());

  const order = {
    lines,
    address: {
      receiver_name: 'Khách Kiểm Thử Tải',
      receiver_phone: '0912345678',
      ward_code: data.ward,
      street: `Số ${1 + (n % 200)}, đường Kiểm Thử`,
    },
    guest_email: `loadtest+${n}@${EMAIL_DOMAIN}`,
    payment_method: 'COD',
    expected_total: priced.total,
  };
  const key = uuid4();
  const res = post(`${CORE_URL}/orders`, order, 'POST /orders', 'write', { 'Idempotency-Key': key });
  if (res.status === 409 && (json(res) || {}).code === 'OUT_OF_STOCK') {
    refused.add(1);
    return;
  }
  const out = res.status === 201 ? json(res) : null;
  const ok = check(res, {
    'order 201': (r) => r.status === 201,
    'order is COD, waiting for confirmation': () =>
      out !== null && out.payment.method === 'COD' && out.order.status === 'AWAITING_CONFIRMATION',
    'order total as quoted': () => out !== null && out.order.total === priced.total,
  });
  if (!ok || out === null) {
    console.warn(`order ${n} failed: ${res.status} ${res.body}`);
    return;
  }
  placed.add(1);
  checkoutTime.add(Date.now() - started);

  if (REPLAY_EVERY > 0 && n % REPLAY_EVERY === 0) {
    const again = post(`${CORE_URL}/orders`, order, 'POST /orders', 'write', { 'Idempotency-Key': key });
    replayed.add(1);
    check(again, {
      'replay answers the same order': (r) =>
        r.status >= 200 && r.status < 300 && (json(r) || { order: {} }).order.code === out.order.code,
    });
  }
  sleep(THINK_SECONDS);
}

export function teardown(data) {
  // Iteration n used slot n: with ITERATIONS only the first ones, otherwise possibly all.
  const iterations = __ENV.ITERATIONS ? Number(__ENV.ITERATIONS) : data.capacity;
  const used = data.pool.slice(0, Math.min(data.pool.length, iterations));
  const slugs = [...new Set(used.map((slot) => slot.slug))];
  const ids = new Set(used.map((slot) => slot.variant_id));
  let soldOut = 0;
  for (const slug of slugs) {
    const detail = productDetail(CORE_URL, slug);
    if (!detail) continue;
    for (const variant of detail.variants) {
      if (ids.has(variant.id) && !variant.in_stock) {
        soldOut += 1;
        console.error(`variant ${variant.id} of ${slug} sold out: the run oversold or someone else bought`);
      }
    }
  }
  check(soldOut, { 'no variant of the pool sold out': (count) => count === 0 });
}
