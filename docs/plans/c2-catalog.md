# Plan: catalog and seed (roadmap C2, UC05, rev 2, 2026-12-01, approved; D1 of section 8 is still open)

Design: B1 `UC05`, `6-2`, `6-3`; B2 `UC05`; B4 `categories-size-charts`, `products`, `product-variants`,
`product-images`, `promotions`, `settings`, `8-1`, `8-3`; B5 `1-1`..`1-3`, `3-1` (`/settings/public`), `3-2`, `7-2`; B6
`2`, `3-2`, `3-4`; B8 S01–S04b and mobile; ADR 0003. Class and method names follow B6.

## 1. core_api

| Layer | Content |
| --- | --- |
| Database | migration 0003: `categories`, `size_charts`, `products`, `product_variants`, `product_images`, `promotions`, `settings`, `setting_history` with the B4 constraints and cascades; indexes `products(category_id, status)`, `product_images(product_id, position)`, `promotions(product_id, starts_at)`, `setting_history(setting_key, created_at)`; extension `unaccent` in schema `core` (trusted, so `mirra_core` should be able to create it: the migration test proves it) |
| domain | `PriceCalculator.effective_price(base, promotions, at)`, `ProductFilter`, `ImageKind`, `Slot`, size order, `SettingSchemaRegistry` (`validate`, `is_public`, the 23 keys of B5 `7-2`), plain seed records |
| core | `ObjectStorage` (`put`, `delete`, `public_url`, `signed_url`) and `MinioStorage` (B6 `2`; new dependency `minio`); `SettingsProvider` already exists |
| repositories | `ProductRepository` (`get_by_slug`, `search`), `VariantRepository`, `PromotionRepository.active_for`, `SettingRepository`, `SettingHistoryRepository` |
| services | `CatalogService` (`list_categories`, `list_products`, `get_product`), `PricingService.effective_prices`, `SettingsService.public`, `DbSettingsProvider`, `SeedService` |
| schemas, api | `CategoryOut`, `ProductCard`, `ProductDetail`; the routes of section 3, all public |
| adapters, workers | `SeedArchive` (reads and validates the zip in memory, extracts nothing); command `seed [--zip PATH]` (default `../ai_service/data/seed/mirra-data.zip`) |
| config, compose | `MINIO_ENDPOINT`, `MINIO_PUBLIC_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_SECURE`; one-off service `core-seed` with the zip mounted (it is outside the build context); `.env.example`, README |

Rules:
1. Effective price = the lowest active `sale_price` (`starts_at <= at < ends_at`), never above `price`.
2. Price filters and `sort=price` page over the effective price, so `ProductRepository.search` needs the same rule in
   SQL. A parity test holds the SQL and `PriceCalculator` together; shown prices come from `PricingService` only.
3. `q`: every word must match `name`, `name_vi` or `description`, case and accents ignored, word prefixes allowed; a
   non-blank `q` without a letter or digit finds nothing
   (PostgreSQL full text, `simple` configuration). No new index for 193 products.
4. `DbSettingsProvider` keeps no long-lived cache until C9 adds updates and their invalidation.
5. Not in C2: `PublishPolicy`, `FileValidator`, admin writes (C8); catalog events and `/internal` (C3); reviews (C9).

## 2. Seed

`uv run python -m core_api.workers seed`: validate everything first, upload the images, then write all rows in one
transaction. Safe to run twice: rows are never updated or deleted. Products (with their variants, images and
promotions) are loaded only into a catalog without any, so a product staff delete does not come back at the next
start; missing categories, size charts and settings are added (changed after the review, 2026-12-01). Images are
uploaded on every run (same key, same bytes). The bucket `products` is created with anonymous read.

| Table | Rows (checked in the zip) | Natural key | Rules |
| --- | --- | --- | --- |
| `categories` | 10 | `slug` | `jumpsuit` stays empty; `created_at` follows the file's `sort_order` (no column for it) |
| `size_charts` | 3 (`nu_ao_dam`, `nu_quan_chan_vay`, `nu_giay`) | `name` | `measurements` = `{measures, rows}` |
| `products` | 193 | `slug` | per category, in table order of section 8.3 of B4: 51, 7, 6, 18, 25, 73, 0, 2, 3, 8; `PUBLISHED`; `try_on_enabled` on for the 182 non-accessories |
| `product_variants` | 1008 (298 product–colour pairs, 46 colour names) | `sku` | stock 1–30, total 15 007, 145 SKUs ≤ 3, none at 0; weight by category (ADR 0003) |
| `product_images` | 339 rows over **264 distinct photos** (5.75 MB; 75 shared by two products) | (`product_id`, `object_key`) | `MODEL`; `position` counts per colour; one object per distinct content (SHA-256), key = the first path using it, without `images/` |
| `promotions` | 50 (16–24 % off) | product has none yet | `price` = compare-at price if set, else `price_vnd`; `sale_price` = `price_vnd`; window 2026-11-24 to 2027-12-31 |
| `settings`, `setting_history` | 23 + 23 (`actor_id` empty) | `key` | names, types, defaults of B5 `7-2`; `settings.json` is not read |

- Ids are UUIDv5 with the namespace of `scripts/build_fixtures.py`, so core and the fake give a product the same id.
- The file is grouped by category, so "newest" would open on bags: `products.created_at` is assigned round-robin across
  categories, one minute apart, ending 2026-11-24.
- `tryon.terms_version` = `2026-11` (as the fake). `shipping.warehouse_location`: decision D4.
- Seeded elsewhere: Admin by `create-admin` (C1), `faqs` with the shipping-fee correction (C3), provinces and wards
  (C4).

## 3. Endpoints (`/api/v1`)

Design-given: paths, query names, page shape, `snake_case` column names, VND integers, full public image URLs, and what
a detail contains. B5 gives **no response bodies**: field names marked "fake" are assumptions from `fake_store.py`
(`mirra-openapi.yaml` is not in the repository and does not cover the catalog).

| Route | Body | Source |
| --- | --- | --- |
| `GET /categories` | `{items: [{slug, name, slot}]}`, not paged | fake |
| `GET /products` | `{items: [ProductCard], page, page_size, total}` | page: B5 `1-3` |
| `GET /products/{slug}` | `ProductDetail`; hidden or unknown: 404 `NOT_FOUND` | fields: fake |
| `GET /settings/public` | `{settings: {key: value}}`, the 12 public keys | keys: B5; shape: assumed, like the fake's internal one |

- `ProductCard` (fake): `id, slug, name, name_vi, category` (slug)`, description, material, price` (base)`, sale_price`
  (null without a promotion)`, try_on_enabled, rating_avg` (null)`, rating_count` (0)`, variants[{id, color, color_hex,
  size, in_stock, effective_price}], images[{url, color, kind, position}]`.
- `ProductDetail` = card + `size_chart {name, measurements}` or null; its variants add `low_stock` (ADR 0016).
- The fake lists `size_chart` in list items too. Nothing in `ai_service` is expected to read it there: B6 separates card
  and detail, so the fake drops it (checked by the `ai_service` tests).
- Order: colours by SKU, then `position`, so `images[0]` is the primary photo (`ai_service` uses it as the thumbnail);
  variants by colour, then size (S–XL, 35–39).
- Query: `q, category, color, size, price_min, price_max, in_stock, on_sale, try_on, ids, sort, page, page_size`. `color`, `size` and
  `in_stock` must hold for the **same** variant; colour matches the exact name, case ignored. `ids` ≤ 30, unknown or
  hidden ones skipped. `sort` = `price`, `-price`, `-created_at` (default), ties by id; anything else, a bad page or too
  many ids: `VALIDATION_ERROR`. Unknown category: empty list.

## 4. web

Routes (B3 `3-4`): `/`, `/products` (filters, sort, page and `q` kept in the address), `/products/[slug]`.

| Screen | In C2 (desktop and 390 px) |
| --- | --- |
| Header, footer | categories menu, search; promo bar threshold from `shipping.free_rules`; returns "7 ngày" |
| S01 | hero (one slide from catalog photos), "Mới", rows by category, two category banners |
| S02, S02b | grid 6 or 4 columns (mobile 2), sort, filter drawer (category, price, one size, one colour from a fixed list, in stock), applied chips, "load more", empty state with "remove filters" (UC05 1a), skeletons |
| S03 | search overlay (preview from `q`, recent searches in the browser), results on `/products?q=` |
| S04, S04b | gallery per colour, price and sale price, swatches, sizes (sold out struck through), low-stock line (D3), description, material, shipping and returns text, size chart drawer of the product's chart, related items of the same category |

Components (B8): ProductCard, Price, Badge, SectionHeader, Breadcrumb, FilterToolbar, Drawer, SwatchPicker, SizePicker,
SizeGuide, Accordion. Zod schemas for section 3. Product photos use `object-fit: contain` on the image background (36 of
the 339 files are not 4:5) and skip Next image optimisation (already small; the media host is not reachable from inside
the web container). Server rendering calls `CORE_API_INTERNAL_URL` and forwards the visitor's `X-Forwarded-For`, or all
visitors share one rate-limit bucket (B5 `1-5`).

Left for later (hidden, not disabled): add to cart, buy now, quantity, cart badge (C4–C5); chat button, Mirra AI blocks,
"Mirra phối cùng", size suggestion in S04b (C3); try-on and webcam buttons (C10); reviews (C9); "Bán chạy" (needs
orders). No API or data in the design, left out: "Set phối", sort "Đề xuất" and "Bán chạy", occasion tabs, sub-category
chips, category counts in search, product code, fit and care text, newsletter (owner).

## 5. ai_service and scripts

`ai_service` stays on the fake until C3. In C2: (a) fix `build_fixtures.py`, which merges photos by the `source` file
name: 24 names stand for different photos, so 12 fixture images of `florence-skirt`, `ingrid-blazer`, `clara-flats` and
`birdie-bag` show other products; key by content as the seed does, rebuild, add a test; (b) apply any change of section
3 or D2/D3 to the fake in the same commit as core (`core_api/CLAUDE.md`).

## 6. Object storage (blocks upload, storage tests and CI)

`minio/minio` is gone from Docker Hub; only this machine's cached copy runs. B3 `5-2` names that image, so any
replacement needs the owner and an ADR. To decide (D1):
1. **Which image**, pinned by tag or digest, for dev compose, CI and production.
2. It must serve the S3 calls of both services (bucket create and check, anonymous-read policy on `products`, put, get,
   delete, signed GET for `tryon`), keep its data in a volume, and offer a health check (today `mc ready local` in
   compose, `/minio/health/live` in CI).
3. Options (availability **not verified** here): (a) the same cached image pushed to the project's own registry (GHCR;
   needs the owner's account and a licence check), smallest change; (b) a pinned MinIO build from another registry; (c)
   another S3 server (e.g. SeaweedFS, Garage), most work to re-test.

Proposal: (a), else (b). Without a decision, code and unit tests (fake storage) can proceed and the seed can run on this
machine, but C2 cannot meet the definition of done (CI green) and its storage tests would turn the `core_api` CI job red
too. They are not to be skipped.

## 7. Tests

| ID | Checks |
| --- | --- |
| CAT-01 | `PriceCalculator`: none, active, future, expired, both boundaries, sale above base, several |
| CAT-02 | migration 0003 up, down, up as `mirra_core`; B4 constraints refuse bad rows |
| CAT-03 | archive: counts of section 2; invalid price, colour code, size or missing file stops before any write |
| CAT-04 | seed: counts, price mapping, shared object keys; second run adds nothing; edits survive; failure rolls back |
| CAT-05 | `MinioStorage`: put, anonymous read of `products`, delete, signed URL |
| CAT-06 | list: every filter, same-variant rule, accent-free `q`, `ids`, each sort, paging, hidden excluded, bad input |
| CAT-07 | effective price: SQL filter and sort agree with `PriceCalculator` and the response |
| CAT-08 | detail and categories: shapes, image and variant order, no stock count beyond D3, 404 |
| CAT-09 | `SettingSchemaRegistry` accepts all 23 defaults, refuses wrong types; public returns exactly 12 keys |
| CAT-10 | fixtures: every image has the bytes of its own product's photo |
| WCAT-01..04 | web: card and price, filters to address and back, product colour/size states and size chart, search and empty states |
| WCAT-05 | Playwright, desktop and 390 px (API mocked): home, list, filter, product; no console errors or sideways scroll |
| E2E | seeded stack on one machine: browse, filter, open a product, images load |

Commits: fixtures fix → schema and domain → storage → seed → catalog API → settings → web list → web product, search,
home. Each with its tests green.

## 8. Ambiguities and decisions

| ID | Question | State |
| --- | --- | --- |
| D1 | Object storage replacement (section 6) | **open**; proposal: GHCR copy of the cached image, with an ADR |
| D2 | "Sale", "Đang giảm giá", "Có thử đồ AI" and "Áo" (three categories) need parameters B5 `3-2` lacks | accepted: `on_sale`, `try_on`, comma-separated `category` (ADR 0016) |
| D3 | B8 S04 shows "only n left" at stock ≤ 3; B5 and the fake give `in_stock` only | accepted: `low_stock` on the variants of a detail (ADR 0016) |
| D4 | B5 `7-2` gives no warehouse coordinates (used from C5) | accepted for now: an approximate centre of Hoàng Mai (20.975, 105.864), editable in C9 |

Resolved as follows (owner, 2026-12-01):

| Found | Resolution |
| --- | --- |
| B4 `8-3` says 339 images go to the bucket; B4 `product-images` shares one key per set photo; 264 are distinct | 264 objects, 339 rows |
| ADR 0003, B4, B8: all photos 720×900; 36 are not (up to 720×1082) | never crop; `contain` |
| Seed data lacks promotion dates, publish state, try-on switch | values in section 2 |
| `settings.json`: other key names, flat shipping fee, extra `auth.*`, `backup.*`, `ai.budget_warn_ratio`; FAQ flat fee | B5 wins; FAQ corrected in C3 |
| UC05 searches "tags" in the chosen language; no tag column, content is Vietnamese with English names | section 1 rule 3 |
| UC05/B2: try-on per colour; B4: one flag per product (ADR 0003 requires a photo per colour) | flag from the API; button in C10 |
| B2 opens a product by id and takes the size chart by category; B5 uses the slug, B4 `products.size_chart_id` | B5 and B4 |
| `list_products(f, page)` (B6) has no page size | `page_size` is a field of `ProductFilter` |
| Mockups: "14 ngày", size XS, other measurements, six colour families, model height | 7 days (owner); real data wins |
| 22 of the 75 shared photos pair different first names, against "a set shares its name" | seed as is |
| B3 `5-3` first-deploy seed omits products; B4 `8-3` includes them | one command seeds catalog and settings |

## 9. Left for later milestones (from the review of the backend, 2026-12-01)

- C4, C5: `PricingService.effective_prices` prices hidden products too and opens its own unit of work. Cart and order
  code checks the status and prices inside its own transaction (`of_products`).
- C8: 75 object keys are shared by two products: deleting an image removes the object only when no other row uses it.
  `products.updated_at` is not set on update yet. Text typed by staff is stored in NFC. New uploads get random keys.
- Search reads every published product; with a much larger catalog or long descriptions it needs a stored text search
  vector with a GIN index.
- Deployment (C11): production must refuse the development storage password; `ai_service` needs the separate HTTPS
  flag for the public storage address that core now has.

## 10. Progress

2026-12-01: built and committed on the owner's machine (not pushed, so CI has not run).

- core_api: tables, price rule, settings schemas, MinIO storage, seed, catalog and public settings API; findings of an
  adversarial review fixed. 309 tests at the end of the milestone.
- web: S01–S04b, desktop and 390 px; 196 unit and 58 browser tests (stub core).
- ai_service: fixtures show the right photos; the fake core lists, filters and searches like core; outfit candidates
  keep the search order.
- E2E: a browser journey against core, the seeded database and MinIO passed 16 of 16 steps (desktop and mobile).
- Open: object storage image (D1), so the exit criterion "CI green" is not met; containers not built (plan C0).

