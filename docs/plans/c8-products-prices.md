# Plan: products and prices (roadmap C8: UC17, UC18, UC22; rev 1, 2026-12-04, adopted by default)

A07 is not a promotions screen: in B8 `screen-list.md`, A07 is "FAQ & chính sách" (UC21), A04 is "Thêm / sửa sản phẩm"
(UC17, UC18, UC22), and `c3-agent-on-core.md` says "A07 stays in C8". Promotions go inside A04; C8 also builds the FAQ
screen A07 on the `/admin/faqs` API of C3 (D1).

Design: B1 `UC17`, `UC22`, `2-5`, `2-6`, `6-2` (5 MB, JPG/PNG/WebP); B2 `UC17`, `UC18`, `UC22`; B4 `products`,
`product-variants`, `product-images`, `promotions`, `categories-size-charts`, `8-2-delete-rules`; B5 `1-2`, `3-3`
(`/admin/products*`, `/admin/variants/{id}`, `/admin/images/{id}`, `/try-on`), `3-4` (`/price`, `/promotions`), `4-1`
(`POST /ai/v1/product-drafts`), `6-2` (`product.changed`), `7-1` (`SLUG_TAKEN`, `SKU_TAKEN`, `FLAT_LAY_REQUIRED`,
`NOT_PUBLISHABLE`, `PRODUCT_HAS_ORDERS`, `PROMOTION_OVERLAP`, `DRAFT_FAILED`, `FILE_TOO_LARGE`, `UNSUPPORTED_FILE_TYPE`,
`AI_BUDGET_EXCEEDED`); B6 `3-2` (`CatalogService`, `PricingService`, `PriceCalculator`, `PublishPolicy`, `FileValidator`,
`PromotionRepository.find_overlapping`, `ProductRepository.has_orders`), `4-4` (`ProductDraftService`), `8`; B7 `4-5`; B8
screen list (A03, A04, A07), `ui-standardization` (4:5, 720×900, no cropping). ADRs 0003, 0016, 0019, 0021, 0027.
Needs C7 committed (the admin shell).

Owner decisions: D1–D19 of section 9 adopted as recommended and recorded in ADR 0028, open to the owner's veto.

## 1. core_api

| Layer | Content |
| --- | --- |
| Database | No B4 change; every rule lives in the application. Audit is a log (D17) |
| domain `catalog.py` | `PublishPolicy.check(product, variants, images) -> list[Missing]` (PRICE, VARIANT, IMAGE; D3). `TryOnPolicy.missing_colours(slot, colours, images)`: a colour's reference is its FLAT_LAY photo, else its MODEL photo with the lowest `position`; a photo with no colour counts for every colour; ACCESSORY never (ADR 0003 §5). `FileValidator.validate(data, declared) -> ImageFacts`: sniffs JPEG/PNG/WebP, ≤ 5 MB, ≤ 40 Mpx, ratio 4:5 ±1 %, at least 480×600 (D9). `slugify(name)`. `next_sku(product_no, colour_index, size)` → `MR###-C#-SIZE` (D7). `DEFAULT_WEIGHT_GRAM` moves here from the seed. `MAX_IMAGES_PER_COLOUR = 10` |
| domain `pricing.py` | `PriceCalculator` unchanged. `PromotionRule.check(base, sale, start, end, others)`: `sale < base`, `start < end`, no overlap on `[start, end)`, adjacent windows allowed |
| repositories | `ProductRepository`: `admin_search`, `get_locked`, `has_orders`, `has_history`, `slug_exists`, `max_sku_number`. `VariantRepository.has_history`. `ImageRepository.key_in_use(key, except_id)` (shared set photos). `PromotionRepository.list_for`, `find_overlapping`. `SizeChartRepository.list` |
| services | `CatalogService`: `admin_list`, `admin_get`, `create_product`, `update_product`, `delete_product`, `add_variant`, `update_variant`, `delete_variant`, `upload_image`, `update_image`, `delete_image`, `set_try_on`. `PricingService`: `set_price`, `list_promotions`, `create_promotion`, `update_promotion`, `delete_promotion`. Every write: one unit of work, lock the product row, `updated_at = now`, NFC text, an audit log line (D17), at most one `product.changed` in `after_commit` (rule 4). Storage written before the row, cleaned after commit (rule 6) |
| api | `api/admin_products.py` (Staff routes of B5 3-3 plus `GET /admin/size-charts`), `api/admin_pricing.py` (Admin routes of B5 3-4). Schemas in `schemas/admin_catalog.py` with `extra="forbid"` (a Staff `PATCH` with `price` → 422, UC17.2). Dependencies `python-multipart`, `pillow` |
| errors | Unique violations mapped: slug → `SLUG_TAKEN`, SKU → `SKU_TAKEN`, (product, colour, size) → `VALIDATION_ERROR` (D6) |

## 2. Endpoints (`/api/v1`; pages B5 1-3, `page_size ≤ 100`; Staff = STAFF or ADMIN)

| Route | Body and answer |
| --- | --- |
| `GET /admin/products` (Staff) | `?q=&category=a,b&status=HIDDEN\|PUBLISHED&priced=true\|false&page=&page_size=` → page of `AdminProductRow = {id, slug, name, name_vi, category: {slug, name, slot}, status, price \| null, sale_price \| null, try_on_enabled, ai_generated, variant_count, stock_total, thumbnail_url \| null, updated_at}`, newest `updated_at` first |
| `POST /admin/products` (Staff) | `{name 1–200, name_vi? ≤200, slug? ≤220, category: slug, size_chart_id?, description 1–5000, material? ≤200, ai_generated? = false}` → 201 `AdminProduct`, HIDDEN, no price. Unknown category or size chart → `VALIDATION_ERROR`; a typed slug taken → `SLUG_TAKEN`; a generated slug gets `-2`, `-3` |
| `GET /admin/products/{id}` (Staff) | `AdminProduct = AdminProductRow + {description, material, size_chart: {id, name} \| null, variants: [{id, sku, color, color_hex, size, weight_gram, stock, has_history}], images: [{id, url, color, kind, position, is_tryon_reference}], colours: [{color, color_hex, has_reference}], publish_missing: [PRICE\|VARIANT\|IMAGE], can_delete}` |
| `PATCH /admin/products/{id}` (Staff) | Any POST field plus `status`. `slug` only while HIDDEN (D8). `status: PUBLISHED` needs a price and `PublishPolicy` → `NOT_PUBLISHABLE` 409 with `extensions.missing`. A move to ACCESSORY sets `try_on_enabled = false` |
| `DELETE /admin/products/{id}` (Staff) | 204; order lines or ledger rows → `PRODUCT_HAS_ORDERS` 409 (D5) |
| `POST /admin/products/{id}/variants` (Staff) | `{color 1–50, color_hex? #rrggbb, size 1–10, sku? ^[A-Z0-9-]{3,50}$, weight_gram? > 0, stock ≥ 0 = 0}` → 201 variant; an existing colour gives its hex; `stock > 0` writes a RECEIVE ledger row "Nhập ban đầu" with the actor |
| `PATCH /admin/variants/{id}` (Staff) | `{sku?, color_hex?, weight_gram?, color?, size?}`; a new hex goes to every variant of the colour; `color`/`size` only without history; `stock` → 422 |
| `DELETE /admin/variants/{id}` (Staff) | 204; history → `PRODUCT_HAS_ORDERS`; last variant of a PUBLISHED product → `NOT_PUBLISHABLE` |
| `POST /admin/products/{id}/images` (Staff) | multipart `file`, `kind = MODEL\|FLAT_LAY`, `color?`, `position?` → 201 image. `FILE_TOO_LARGE` 413, `UNSUPPORTED_FILE_TYPE` 415, `VALIDATION_ERROR` "Ảnh phải tỉ lệ 4:5" |
| `PATCH /admin/images/{id}` (Staff) | `{position?, color?, kind?}`; the colour renumbered 0..n-1 → `{items: image[]}` |
| `DELETE /admin/images/{id}` (Staff) | 204; last reference of a colour while try-on is on → `FLAT_LAY_REQUIRED`; last photo of a PUBLISHED product → `NOT_PUBLISHABLE` |
| `PUT /admin/products/{id}/try-on` (Staff) | `{enabled}` → 200 `AdminProduct`; `FLAT_LAY_REQUIRED` 409 with `extensions: {reason: ACCESSORY \| MISSING_REFERENCE, colors}`; off always allowed |
| `PUT /admin/products/{id}/price` (Admin) | `{price 1–100 000 000, publish: bool}` → 200 `AdminProduct`; `publish: true` runs `PublishPolicy` |
| `GET /admin/products/{id}/promotions` (Admin) | `{items: [{id, product_id, sale_price, starts_at, ends_at, state: SCHEDULED\|ACTIVE\|ENDED}]}`, newest first |
| `POST /admin/products/{id}/promotions` (Admin) | `{sale_price > 0, starts_at, ends_at}` → 201; no price, `sale_price ≥ price` or `starts_at ≥ ends_at` → `VALIDATION_ERROR`; overlap → `PROMOTION_OVERLAP` 409 with `extensions.promotion_id` |
| `PATCH /admin/promotions/{id}`, `DELETE` (Admin) | Same checks; ENDED read-only (D15) |
| `GET /admin/size-charts` (Staff) | `{items: [{id, name}]}` (D14) |

## 3. Behaviour the design leaves open

1. Unit of work: lock the product, validate, write, `updated_at`, audit line, `after_commit` (event, orphaned objects),
   commit, re-read `AdminProduct`. Variant, image and promotion writes lock their parent product.
2. Uploads: read at most 5 MB + 1 byte, `FileValidator`, re-encode WebP (quality 90) after EXIF rotation, metadata
   stripped, never cropped, shrunk only above 1440×1800; key `uploads/{product_id}/{uuid4}.webp` written before the row;
   deleted in a `finally` on rollback.
3. Prices come only from `PriceCalculator`; a new price or promotion takes effect on the next read; carts get
   `PRICE_CHANGED` at checkout; orders keep their snapshot (BR04).
4. Events: one `product.changed` per unit of work, only for writes that change the index document or visibility:
   CREATED, VISIBILITY (status change), UPDATED (name, name_vi, description, material, category, set of colours),
   DELETED. Prices, promotions, photos, try-on, SKU, weight and stock send nothing (D16).
5. Exit "within a minute": commit → XADD → `IndexSyncConsumer` → embed → upsert, a few seconds; hiding is immediate since
   `/products?ids=` returns only PUBLISHED products.
6. Photo deletion after commit only if `key_in_use` finds no other row (shared set photos, product delete).
7. Try-on per colour: the flag stays per product; `VariantInfo.tryon_image_url` is null for a colour without a reference
   and ai_service refuses it (`TRYON_NOT_AVAILABLE`).
8. Audit: structured log `catalog.audit {actor_id, role, action, product_id, fields}`; initial stock also gets a ledger
   row with the actor.
9. SKU numbering: `max_sku_number() + 1` under an advisory lock; a `SKU_TAKEN` race retried once.

## 4. Publish and try-on rules

| Situation | Rule | Source |
| --- | --- | --- |
| Create | HIDDEN, no price; `ai_generated` from the form | B2 UC17, B4 |
| Publishable | price > 0, ≥ 1 variant, ≥ 1 photo of a variant colour or of every colour; else `NOT_PUBLISHABLE` with `missing` | B1 UC22.1, B2 UC22, B5 7-1 |
| First publish | Admin, `PUT /price {publish: true}` | B1 UC22.1, B5 3-4 |
| Hide or show later | Staff `PATCH status` once priced | B5 3-3, B4 8-2 |
| Published product loses its last variant or photo | Refused (`NOT_PUBLISHABLE`) | D3 |
| Enable try-on | Not ACCESSORY; every variant colour has a reference; else `FLAT_LAY_REQUIRED` | B1 UC17.4, B5 3-3, ADR 0003 |
| New colour while try-on is on | Allowed; not tryable until it has a photo | D4 |
| Last reference photo of a colour deleted while on | `FLAT_LAY_REQUIRED` | D4 |
| Category becomes ACCESSORY | `try_on_enabled = false` in the same transaction | B4 |
| Hidden: shop / carts / orders / assistant | `NOT_FOUND`; cart line `purchasable: false`, adding → `PRODUCT_UNAVAILABLE`; orders untouched; VISIBILITY event → `visible = false`, `VariantInfo.published = false` | BR03, ADR 0021, BR04, B5 6-2 |
| Delete | Only without order lines or ledger rows; then DELETED | B4 8-2, D5 |

## 5. web (desktop only, ADR 0027 D12)

| Screen | Content |
| --- | --- |
| Shell | Sidebar gains "Sản phẩm" (`/admin/products`) and "FAQ & chính sách" (`/admin/faqs`); namespaces `admin.products`, `admin.faqs` |
| A03 `/admin/products` | Table: 4:5 thumbnail, name and name_vi, category, price (or "Chưa có giá") with the sale price, status, try-on, AI badge, variants and stock, last change; filters in the URL: search, category, status, "chưa có giá"; pagination; "Thêm sản phẩm" |
| A04 `/admin/products/new`, `/admin/products/[id]` | **Thông tin** (name, name_vi, slug locked once published, category, size chart, material, description). **Tạo nháp từ ảnh** (new product only): 1–4 files + a note → `aiApi` multipart `POST /ai/v1/product-drafts` → fills the form, colours as suggestions, mark "Do AI tạo, hãy kiểm tra"; `DRAFT_FAILED`/`AI_BUDGET_EXCEEDED` → message; checkbox "Dùng ảnh này làm ảnh sản phẩm" (D13). **Biến thể** (colour × sizes helper, hex picker, SKU auto when empty, weight prefilled, stock read-only with links to A05/A06, delete disabled with history). **Ảnh** (groups per colour + "mọi màu", 4:5 preview, order, kind, delete, reference mark, warning for a colour without a reference). **Thử đồ** (switch; ACCESSORY disabled with a reason; errors with `extensions.colors`). **Giá & hiển thị** (Admin: price + "Công khai"; Staff: price read-only + hide/show). **Khuyến mãi** (Admin: table with state chips, dialog with Vietnam-time start/end → UTC; `PROMOTION_OVERLAP` highlights the clash) |
| A07 `/admin/faqs` | FAQ and POLICY tabs, active switch, create, edit, delete on the C3 API (D1) |
| `lib/admin/catalog.ts`, schemas | zod for section 2; uploads as `FormData`; queries invalidated after writes |

## 6. ai_service

| Change | Why |
| --- | --- |
| `ProductDraft` gains optional `name_vi`; the prompt asks for a Vietnamese descriptive name | ADR 0003, 0019; D12 |
| `IndexSyncConsumer`, `SearchIndexService`: no change | B5 6-2, B7 4-5 |
| Fake core: no admin product routes (no tool calls them) | core_api/CLAUDE.md |
| CORS and auth for `/ai/v1/product-drafts` from the web origin verified; the Staff check stays in `ProductDraftService` | B5 4-1 |

## 7. Contract cases

| ID | Case |
| --- | --- |
| CON-21 (real core only) | Staff creates, adds a variant and a photo; admin prices and publishes; `index-documents/PRODUCT/{id}` has the new name, name_vi, colours, `visible true`; `/internal/v1/variants` has `published`, `try_on_enabled`, `tryon_image_url` (FLAT_LAY wins); hide → `visible false`, `published false`; delete → 404 |
| CON-22 (fake and real) | `GET /categories`: every item has `slug`, `name`, `slot` |

## 8. Tests and commits

| ID | Checks |
| --- | --- |
| PRD-01 | domain: `PublishPolicy`, `TryOnPolicy`, `slugify`, `next_sku`, `FileValidator` (720×900 passes, 720×960 fails, minimum size, magic bytes vs declared type, 5 MB boundary, decompression bomb), `PromotionRule` |
| PRD-02 | `PriceCalculator` table incl. boundaries; SQL parity with `_effective_price` |
| PRD-03 | API products: create, PATCH, slug rules, Staff `price` → 422, roles, list filters, delete with/without history, `NOT_PUBLISHABLE` |
| PRD-04 | API variants: duplicate colour × size, `SKU_TAKEN`, generated SKU, hex copied, default weight, initial stock ledger row, `stock` refused, delete refused with history |
| PRD-05 | Photos on the test MinIO: stored and public, WebP without EXIF, 413, 415, wrong ratio, reorder, shared key kept, rollback removes the object |
| PRD-06 | Try-on and publish: section 4 row by row |
| PRD-07 | Pricing: price and publish, Staff → `FORBIDDEN`, promotions CRUD, overlap, ENDED read-only, concurrent overlapping inserts; cart, quote and order use the new price |
| PRD-08 | Events: exactly the rule 4 matrix, after commit only, none on rollback or refusals |
| PRD-20 | ai_service: draft `name_vi`, CON-21, CON-22 |
| WPRD-01..05 | web (mocked): A03 filters; A04 create with the draft (success, DRAFT_FAILED, AI_BUDGET_EXCEEDED); variants, photos, try-on errors; Admin vs Staff price and promotions; A07 |
| E2E | `scripts/e2e_catalog.py`: create, variants, photo, price and publish, poll `ai.search_documents` until the name appears (< 60 s); rename (< 60 s); hide → `/products?ids=` empty at once |

Commits, each green: plan and ADR 0028 → `feat(core_api): catalog rules in the domain` → `feat(core_api): staff
product, variant and photo management with product.changed` → `feat(core_api): try-on switch and publishing` →
`feat(core_api): admin prices and promotions` → `feat(ai_service): Vietnamese name in product drafts, CON-21..22` →
`feat(web): product list and editor with the AI draft` → `feat(web): prices and promotions in the editor` →
`feat(web): FAQ and policy screen` → E2E and progress.

## 9. Conflicts, gaps and decisions (adopted; ADR 0028)

| ID | Question | Decision |
| --- | --- | --- |
| D1 | Roadmap lists A07 for C8; B8 says A07 is FAQ, UC22 belongs to A04 | Promotions inside A04; A07 is the FAQ screen |
| D2 | Who publishes | Admin's first publish through `/price`; Staff hide/show through PATCH once priced |
| D3 | What is publishable; `MISSING_FIELDS` vs `NOT_PUBLISHABLE` | Price + variant + photo of a variant colour or every colour; `NOT_PUBLISHABLE` with `missing`; removing the last variant or photo while published is refused |
| D4 | Try-on per colour (B1) vs one flag (B4, B5) | Product flag; enabling needs every colour; new colours allowed; deleting the last reference while on refused; ACCESSORY forces it off |
| D5 | Deleting with history | Refused with `PRODUCT_HAS_ORDERS` when order lines or ledger rows exist; withdraw by hiding or stock 0 |
| D6 | Duplicate colour × size | `VALIDATION_ERROR` naming `size` |
| D7 | SKU typed vs generated | Optional, generated when empty, uppercase `[A-Z0-9-]`, `SKU_TAKEN` |
| D8 | Slug rules | From `name`, typed ones checked, editable only while HIDDEN |
| D9 | Image checks | 4:5 ±1 %, ≥ 480×600, WebP without metadata, random key, 10 per colour, refuse rather than crop |
| D10 | Weight on product (UC17.1) or variant (B4) | Per variant, prefilled per category |
| D11 | Tags without a column | Not stored |
| D12 | Draft without `name_vi` | Optional `name_vi` added |
| D13 | Reusing draft photos | Opt-in checkbox; uploaded after create; 4:5 check applies |
| D14 | No size-chart list; categories seeded | `GET /admin/size-charts`; categories read-only; size charts editable in C9 |
| D15 | Promotion details | Fixed sale price per product; half-open windows, adjacent allowed; ENDED read-only; a later lower base price allowed (calculator takes the minimum), A04 flags it |
| D16 | Which writes publish `product.changed` | Only index-document or visibility changes |
| D17 | Audit without a column | `catalog.audit` log + ledger `actor_id` |
| D18 | Category as slug or id | Slug |
| D19 | `GET /admin/products` parameters | `q`, `category`, `status`, `priced`, `page`, `page_size` |

## 10. Progress

2026-12-05: built, tested and pushed (branch `feat/core-api-foundation`).

- core_api (`e7614e5` and the commit before it): domain rules, staff products, variants, photos (WebP, random keys,
  shared keys kept), try-on switch and publishing, Admin prices and promotions, `product.changed` per rule 4, audit
  log lines. 1617 tests. Dependencies pillow 13.0.0 and python-multipart 0.0.34.
- ai_service (`222c077`): `name_vi` in drafts, the draft route documented, the CORS preflight pinned; CON-21 (create →
  publish → index → hide → delete on the real core) and CON-22. Contract run: 146 real cases, 0 failed.
- web (`f0545bd`): A03, A04 with the AI draft, variants, photos, try-on, price and promotions, A07 FAQ. 628 unit tests;
  Playwright 170 + the 7 admin product cases on desktop (one real UI bug fixed on the way: two filters changed
  quickly lost the first).
- Choices beyond the plan, kept: `publish: false` on `PUT /price` leaves the status alone; changing colour or size of a
  variant with history answers `PRODUCT_HAS_ORDERS`; an ENDED promotion answers `VALIDATION_ERROR` on `ends_at`; an
  unknown category weight is refused instead of guessed; EXIF orientation is applied before the 4:5 check.
- To revisit (owner): by D5 a variant created with initial stock gets a RECEIVE ledger row and can never be deleted.
- Not done: the click test of the admin screens on the real services needs an Admin login (owner-todo row 8); the
  "within a minute" exit is covered by CON-21 and the index consumer, not yet by `scripts/e2e_catalog.py`.
- 2026-12-19: the admin screens were click-tested with a real Admin; findings and fixes in
  `docs/evidence/click-tests/README.md`.
