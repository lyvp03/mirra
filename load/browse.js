// B9 load: browsing (reads), ramping to about 50 VUs. A visitor opens a page of the product list,
// then one product of it, as the web does: the core API answers (kind `read`) and, unless
// PAGES=false, the server-rendered pages of the web too (kind `page`).
//
//   k6 run load/browse.js                                   # B9 shape: ramp to 50 VUs
//   k6 run -e VUS=2 -e DURATION=15s load/browse.js          # a short check
//
// Env: BASE_URL (or CORE_URL, WEB_URL), VUS/DURATION/ITERATIONS, RAMP, HOLD, TARGET_VUS (50),
// THINK_SECONDS (1), PAGES (true). See load/README.md for the rate limits to raise first.
import { check, sleep } from 'k6';

import { allProducts } from './lib/catalog.js';
import { CORE_URL, ramp, scenario, thresholds, THINK_SECONDS, WEB_URL } from './lib/config.js';
import { get, json, pick } from './lib/http.js';

const PAGES = (__ENV.PAGES || 'true') !== 'false';
const SORTS = ['-created_at', 'price', '-price']; // ProductSort (B5 3-2)

const endpoints = { 'GET /products': 'read', 'GET /products/[slug]': 'read' };
if (PAGES) {
  endpoints['web /products'] = 'page';
  endpoints['web /products/[slug]'] = 'page';
}

export const options = {
  scenarios: scenario('browse', ramp(Number(__ENV.TARGET_VUS || 50))),
  thresholds: thresholds(endpoints),
};

export function setup() {
  const products = allProducts(CORE_URL);
  if (products.length === 0) throw new Error('The catalog is empty: seed it first');
  return { pages: Math.ceil(products.length / 20), slugs: products.map((p) => p.slug) };
}

export default function (data) {
  const page = 1 + Math.floor(Math.random() * Math.min(data.pages, 5)); // most visitors stay early
  const sort = pick(SORTS);
  const list = get(`${CORE_URL}/products?page=${page}&sort=${sort}`, 'GET /products');
  const body = json(list);
  check(list, {
    'list 200': (r) => r.status === 200,
    'list has products': () => body !== null && body.items.length > 0,
  });
  if (PAGES) {
    const html = get(`${WEB_URL}/products?sort=${sort}`, 'web /products', 'page', { Accept: 'text/html' });
    check(html, { 'list page 200': (r) => r.status === 200 });
  }
  sleep(THINK_SECONDS * (0.5 + Math.random()));

  const slug = body && body.items.length ? pick(body.items).slug : pick(data.slugs);
  const detail = get(`${CORE_URL}/products/${encodeURIComponent(slug)}`, 'GET /products/[slug]');
  check(detail, {
    'detail 200': (r) => r.status === 200,
    'detail has variants': (r) => r.status === 200 && (json(r) || { variants: [] }).variants.length > 0,
  });
  if (PAGES) {
    const html = get(`${WEB_URL}/products/${encodeURIComponent(slug)}`, 'web /products/[slug]', 'page', {
      Accept: 'text/html',
    });
    check(html, { 'product page 200': (r) => r.status === 200 });
  }
  sleep(THINK_SECONDS * (0.5 + Math.random()));
}
