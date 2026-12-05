// B9 load: search and filters (UC05), 20 VUs. Each iteration runs one full-text search (`q`,
// with and without Vietnamese accents) and one filtered list (category, colour, size, price,
// in stock, on sale, try-on, sort), the way the list page asks core.
//
//   k6 run load/search.js                                   # 20 VUs for DURATION (3m)
//   k6 run -e VUS=2 -e DURATION=15s load/search.js          # a short check
//
// Env: BASE_URL (or CORE_URL), VUS/DURATION/ITERATIONS, TARGET_VUS (20), THINK_SECONDS (1).
import { check, sleep } from 'k6';

import { allProducts, categories } from './lib/catalog.js';
import { CORE_URL, scenario, thresholds, THINK_SECONDS } from './lib/config.js';
import { get, json, pick } from './lib/http.js';

// What shoppers type: accented and unaccented, single words and phrases, a few with no match.
const TERMS = [
  'đầm', 'dam', 'đầm dự tiệc', 'dam du tiec', 'váy', 'chân váy', 'chan vay xep ly', 'áo sơ mi',
  'ao so mi trang', 'áo thun', 'croptop', 'quần jeans', 'quan ong rong', 'cardigan', 'áo khoác',
  'blazer', 'linen', 'lụa', 'ren', 'túi xách', 'giày', 'sandal', 'jumpsuit', 'đi làm', 'đi biển',
  'màu kem', 'xanh navy', 'dress', 'blouse', 'skirt', 'xyzzy', 'không có gì',
];
const SORTS = ['-created_at', 'price', '-price'];
const PRICES = [[0, 300000], [300000, 600000], [500000, 1000000], [1000000, null], [null, 500000]];

export const options = {
  scenarios: scenario('search', {
    executor: 'constant-vus',
    vus: Number(__ENV.TARGET_VUS || 20),
    duration: __ENV.DURATION || '3m',
  }),
  thresholds: thresholds({ 'GET /products?q': 'read', 'GET /products?filters': 'read' }),
};

export function setup() {
  const products = allProducts(CORE_URL);
  const colors = new Set();
  const sizes = new Set();
  for (const product of products) {
    for (const variant of product.variants) {
      colors.add(variant.color);
      sizes.add(variant.size);
    }
  }
  return { categories: categories(CORE_URL), colors: [...colors], sizes: [...sizes] };
}

function filters(data) {
  const query = [`sort=${pick(SORTS)}`];
  const add = (probability, part) => {
    if (Math.random() < probability) query.push(part());
  };
  add(0.7, () => `category=${encodeURIComponent(pick(data.categories))}`);
  add(0.4, () => `color=${encodeURIComponent(pick(data.colors))}`);
  add(0.4, () => `size=${encodeURIComponent(pick(data.sizes))}`);
  add(0.3, () => {
    const [low, high] = pick(PRICES);
    return [low === null ? '' : `price_min=${low}`, high === null ? '' : `price_max=${high}`]
      .filter(Boolean)
      .join('&');
  });
  add(0.5, () => 'in_stock=true');
  add(0.2, () => 'on_sale=true');
  add(0.2, () => 'try_on=true');
  add(0.3, () => `page=${1 + Math.floor(Math.random() * 3)}`);
  return query.join('&');
}

function isPage(response) {
  const body = json(response);
  return body !== null && Array.isArray(body.items) && typeof body.total === 'number';
}

export default function (data) {
  const term = pick(TERMS);
  const sort = Math.random() < 0.5 ? '' : `&sort=${pick(SORTS)}`;
  const found = get(`${CORE_URL}/products?q=${encodeURIComponent(term)}${sort}`, 'GET /products?q');
  check(found, { 'search 200': (r) => r.status === 200, 'search is a page': isPage });
  sleep(THINK_SECONDS * (0.5 + Math.random()));

  const filtered = get(`${CORE_URL}/products?${filters(data)}`, 'GET /products?filters');
  check(filtered, { 'filter 200': (r) => r.status === 200, 'filter is a page': isPage });
  sleep(THINK_SECONDS * (0.5 + Math.random()));
}
