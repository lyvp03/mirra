# Plan: fixtures and fake core v2 (roadmap M1, rev 1, 2026-11-29)

Run under the owner's go-ahead for the whole roadmap; no separate approval round.
Design: B7 `7-5` (fixture files), `7-7` (about 20 products, real error codes); B5 `1-2..1-4`, `3-2`, `3-3`, `4-2`,
`7-1`, `7-2`; B6 `3-3` (order state table); B4 core tables; ADR 0003 (catalog rules).

## 1. Files
- `scripts/build_fixtures.py`: reads `ai_service/data/seed/mirra-data.zip`, writes the four fixtures. Deterministic
  (UUIDv5 from slug / SKU). A test fails when the committed files differ from a fresh build.
- `src/ai_service/eval/fixtures/{catalog,faqs,users,orders}.json` (replace `data/seed/{catalog,faqs}.json`).
- `eval/fake_store.py` (state and read views), `eval/fake_orders.py` (cart, orders, admin),
  `eval/fake_core_api.py` (routing only).
- `core/errors.py`: pass-through core codes `OUT_OF_STOCK`, `PRODUCT_UNAVAILABLE`, `INVALID_TRANSITION`,
  `CANNOT_CANCEL`, `PHONE_CHECK_REQUIRED` (all 409), so `HttpCoreApiClient` keeps them for the agent.

## 2. Fixture content
- 23 products covering all slots (`jumpsuit` empty). Edits on top of the real data: `ingrid-blazer` hidden;
  `ophelia-blouse` try-on off; `fleur-top` size L and `adele-midi-dress` colour Trắng out of stock; `ivy-midi-dress`
  carries an injected instruction in its description (B7 7-4); a few ratings.
- Price per ADR 0003: `price` = compare-at price if set, `sale_price` = the lower price.
- Products that share a photo use the same image URL (ADR 0003).
- Users `cus_lan`, `cus_mai`, `cus_new`, `staff_hoa`, `admin_minh` (fake e-mail and phone numbers).
- Orders in all 8 statuses, including a Guest COD order not yet phone-checked.

## 3. Fake core contract (response bodies are not in the design: provisional until core-api exists)
Field names follow B4 columns (B5 1-2). Lists use the B5 page shape.

| Route | Body |
| --- | --- |
| `GET /categories` | `{items: [{slug, name, slot}]}` |
| `GET /products`, `GET /products/{slug}` | product: `id, slug, name, name_vi, category, description, material, price, sale_price, try_on_enabled, rating_avg, rating_count, variants[{id, color, color_hex, size, in_stock, effective_price}], images[{url, color, kind, position}], size_chart{name, measurements} or null`. Hidden = absent / 404. No stock counts (public API) |
| `GET /cart`, `PUT`/`DELETE /cart/items/{variant_id}` | `{items: [{variant_id, product_slug, product_name, color, size, quantity, unit_price, in_stock}], subtotal}` |
| `GET /orders`, `GET /orders/{code}` | summary `{code, status, created_at, total, payment{method, status}, tracking_no}`; detail adds `items, shipping_fee, receiver_name, history[]` |
| `GET /admin/orders`, `/{id}` | adds `id, receiver_phone, email, phone_call_checked`; filters `status, from, to, q` |
| `POST /admin/orders/{id}/{action}` | B6 3-3 transition table with stock and payment side effects |
| `GET /admin/inventory?low_stock=true` | `{items: [{variant_id, sku, product_name, color, size, stock}]}` |
| `GET /admin/reports/summary?from&to` | `{from, to, revenue, orders_by_status, top_products[{product_name, quantity, revenue}]}`; revenue = delivered orders |
| internal `/internal/v1/variants?ids=` | B5 4-2 fields |
| internal `/internal/v1/settings` | `{settings: {key: value}}`, keys and defaults of B5 7-2 |
| internal index-documents | unchanged (ADR 0004) |

Auth: `None` token on a protected route → `UNAUTHENTICATED`; wrong role → `FORBIDDEN`; someone else's order →
`NOT_FOUND`. A token is `fake.token_for(key)` or a dev JWT (read without verification, test code only).

## 4. Tests
FX-01 fixtures match the generator; FX-02 content rules of section 2; FC-01..FC-09 one group per route family
including every error code; existing tests move to the new slugs.
