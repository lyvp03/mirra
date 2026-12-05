// The public catalog, read once in setup() (B5 3-2; UC05).
import { get, json } from './http.js';

const PAGE_SIZE = 100; // the largest page core allows

/** Every product card matching `query` (e.g. "in_stock=true"), page by page, up to `limit`. */
export function allProducts(coreUrl, query = '', limit = 1000) {
  const items = [];
  for (let page = 1; items.length < limit; page += 1) {
    const sep = query ? `&${query}` : '';
    const res = get(`${coreUrl}/products?page_size=${PAGE_SIZE}&page=${page}${sep}`, 'GET /products', 'setup');
    const body = json(res);
    if (res.status !== 200 || !body) {
      throw new Error(`GET /products failed: ${res.status} ${res.body}`);
    }
    items.push(...body.items);
    if (page * PAGE_SIZE >= body.total || body.items.length === 0) break;
  }
  return items.slice(0, limit);
}

export function categories(coreUrl) {
  const res = get(`${coreUrl}/categories`, 'GET /categories', 'setup');
  if (res.status !== 200) throw new Error(`GET /categories failed: ${res.status}`);
  return res.json('items').map((item) => item.slug);
}

export function productDetail(coreUrl, slug, kind = 'setup') {
  const res = get(`${coreUrl}/products/${encodeURIComponent(slug)}`, 'GET /products/[slug]', kind);
  return res.status === 200 ? json(res) : null;
}
