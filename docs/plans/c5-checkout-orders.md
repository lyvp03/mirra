# Plan: checkout and orders, cash on delivery (roadmap C5, UC07, UC09, UC10, UC29, rev 1, 2026-12-03, approved)

Design: B1 `2-2`, `5-1`, `6-2`, `6-3`, `UC09`, `UC10`, `UC29` (UC07's full text is in the SRS, B1 `1-1`); B2 `UC07`,
`UC09`, `UC10`, `UC29`, `8-3`; B4 `orders`, `order-items`, `order-status-history`, `payments`, `inventory-ledger`,
`6-2`, `7`, `8-1`, `8-2`; B5 `1-2`, `1-5`, `2-3`, `2-4`, `2-6`, `3-2`, `3-3`, `5-1`, `6-2`, `6-3`, `7-1`, `7-2`,
`8-2`; B6 `2`, `3-3`, `3-3-1`, `5-1`, `6-2`, `7-2`, `8`; B7 `4-2`, `4-4` (`get_my_orders`); B8 S07, S09, S10,
S17, S18, M-Checkout; B9 test table C1–C5, D1; ADRs 0021, 0022. Class, method and error names follow B6 and
B5 `7-1`. Needs C4 committed; the real provinces and wards (ADR 0022) are in.

Owner decisions (2026-12-03): D1–D12 of section 9 approved as proposed, recorded in ADR 0025; D1 keeps the approximate warehouse point until exact coordinates are given.

## 1. core_api

| Layer | Content |
| --- | --- |
| Database | 0008 `orders` (B4 4.11: `id`, `code varchar(12) UNIQUE`, `user_id` NULL FK, `guest_email`, `guest_token_hash char(64)`, receiver fields, `ward_code` FK wards, `street`, `shipping_fee CHECK ≥ 0`, `status CHECK` 8 values, `tracking_no`, `created_at`, `updated_at`; table CHECK user or guest pair), `order_items` (PK `order_id, variant_id`, snapshot columns, `unit_price > 0`, `quantity 1–10`), `order_status_history` (`id`, `order_id` cascade, `status`, `actor_id` NULL, `note`, `created_at`), `payments` (B4 4.14, all columns now so C6 adds none), `inventory_ledger` (B4 4.15, `delta ≠ 0`, `reason CHECK` 5 values); indexes of B4 8-1 (`orders (user_id, created_at DESC)`, `orders (status, created_at)`, `order_items (variant_id)`, `order_status_history (order_id, created_at)`, `inventory_ledger (variant_id, created_at)`); sequence `core.order_code_seq` (rule 7) |
| domain (`domain/orders.py`, `domain/shipping.py`, `domain/inventory.py`) | `OrderStatus` (8), `PaymentMethod`, `PaymentStatus`, `LedgerReason` (RECEIVE, ADJUST, ORDER_PLACED, ORDER_CANCELLED, RETURNED), `ActorKind` (BUYER, STAFF, ADMIN, SYSTEM); `OrderStateMachine` (`TRANSITIONS`, `can`, `transition -> list[SideEffect]`, section 4); `StockPolicy` (`take`, `give_back`, `adjust`, `is_low`; `take` raises `InsufficientStock(variant_id, available)`); `ShippingFeeStrategy` + `DistanceTierStrategy.quote(ward, weight_g, subtotal) -> ShippingQuote{distance_km, fee, free}` (haversine × `road_factor`, tiers, weight steps, free rules; B1 6-3); `OrderAccessPolicy.check(order, access, closed_at, now, link_days)`; `OrderCodeGenerator.next()`; `LedgerDraft`, `QuoteCmd`, `PlaceOrderCmd`, `Buyer`, `OrderAccess` |
| repositories | `OrderRepository` (`get_by_code`, `list_by_user(user_id, status, page)`, `search` (C7), `find_expired_unpaid` (C6), `closed_at`, `next_sequence`), `PaymentRepository` (`get_by_order`, `get_by_txn`), `LedgerRepository` (`add_all`), `VariantRepository.lock_many(ids)` (`SELECT … FOR UPDATE` ordered by id; the one cross-component exception of B6 7-2), `AdminUnitRepository.ward_with_names(code)` (lat, lng, ward and province names) |
| services | `OrderService` (`quote`, `place`, `list_mine`, `get`, `cancel_by_buyer`; `staff_transition` C7, `expire_unpaid` C6), `PaymentService.start(order)` (COD: `Payment UNPAID amount = total`; VIETQR branch raises until C6), `PaymentGateway` interface only (adapter in C6); `SettingsProvider` keys `shipping.*`, `order.guest_link_days` |
| adapters, worker | templates `order_placed.html`, `order_cancelled.html`, `order_status_changed.html` (Jinja2, `SUBJECTS` entries) rendered by the existing `EmailConsumer`; `EmailTemplate` already has the names (B5 6-2) |

## 2. Endpoints (`/api/v1`; shapes the plan fixes, one ADR)

| Route | Body and answer |
| --- | --- |
| `POST /checkout/quote` (Public) | `{lines: [{variant_id, quantity 1–10}] ≤ 50, no duplicate variant, ward_code?}` → `QuoteOut = {lines: [QuoteLine], subtotal, weight_g, shipping: {fee, distance_km, free} \| null, total \| null, problems: [{variant_id, code, available?}]}`. `QuoteLine` = `CartLineOut` of C4 (same fields, `quantity` as asked). `problems` codes `NOT_FOUND`, `PRODUCT_UNAVAILABLE`, `OUT_OF_STOCK` (UC07.1: shown, never a 409). Unknown ward: `INVALID_WARD` 422 |
| `POST /orders` (Public, `Idempotency-Key` required) | B5 5-1 body: `{lines, address: {receiver_name, receiver_phone, ward_code, street}, guest_email (guest only), payment_method, expected_total}` → 201 `PlacedOrder = {order: {id, code, status, subtotal, shipping_fee, total, created_at}, payment: {method, status, amount}, order_token \| null}`. Errors `PRICE_CHANGED`, `OUT_OF_STOCK` (`errors[].field = lines.{i}`), `PRODUCT_UNAVAILABLE` 409, `INVALID_WARD` 422, `VALIDATION_ERROR` (missing key, guest without e-mail, Customer sending `guest_email`), `FEATURE_DISABLED` 503 for `VIETQR` until C6 (D4). Staff, Admin: `FORBIDDEN` |
| `GET /orders` (Customer) | `?status=&page=&page_size=` → B5 1-3 page of `OrderSummary = {id, code, status, created_at, subtotal, total, item_count, thumbnail_url, payment: {method, status}, tracking_no}` newest first (the fake's fields plus `id, subtotal, item_count, thumbnail_url`) |
| `GET /orders/{code}` (Owner) | `OrderDetail = OrderSummary + {items: [{variant_id, product_slug, product_name, color, size, unit_price, quantity, thumbnail_url}], shipping_fee, receiver_name, receiver_phone, street, ward_code, ward_name, province_name, payment: {method, status, amount, paid_at}, history: [{status, created_at, note}], can_cancel}`. Guest: header `X-Order-Token` (B5 2-3). Not the owner or wrong token: `NOT_FOUND`; token past `order.guest_link_days` after the closing history row: `ORDER_TOKEN_EXPIRED` 410; no token and no user: `UNAUTHENTICATED` |
| `POST /orders/{code}/cancel` (Owner) | `{reason 1–255}` → 204 (B6 `cancel_by_buyer -> None`; web refetches). Status not AWAITING_PAYMENT or AWAITING_CONFIRMATION: `CANNOT_CANCEL` 409 |
| `POST /orders/{code}/tracking-link` (Public, D2) | `{email}` → 202 always; rotates the guest token and mails the link when the e-mail matches and the link is still valid |

## 3. Behaviour the design leaves open

1. Quote prices come from `PricingService.of_products` at `now`, stock from `get_many` without locks; `subtotal`
   and `weight_g` (sum of `weight_gram × quantity`, B4 `product_variants`) count purchasable lines only. Without
   `ward_code` the fee and total are `null` (S07 "—").
2. Free shipping zeroes the whole fee, weight surcharge included (B1 6-3 "miễn phí ship"). Tier boundaries are
   inclusive on the upper side (≤ 10 km is tier one); weight surcharge is
   `ceil((weight_g − free_grams) / step_grams) × fee_per_step` when the weight exceeds `free_grams`. Test cases
   C1–C5 of B9.
3. `place` is one unit of work: `advisory_lock(hash(key))` → idempotency check (rule 5) → `lock_many` →
   published-and-priced check (`PRODUCT_UNAVAILABLE`) → prices → ward (`INVALID_WARD`) → shipping quote →
   `total == expected_total` else `PRICE_CHANGED` → `StockPolicy.take` (mutates the locked `stock`, returns
   `LedgerDraft`s with `ORDER_PLACED`, `order_id`, `actor_id` = user or null) → `OrderCodeGenerator` → `Order`
   (status from `OrderStateMachine.TRANSITIONS` row "(new)": COD → AWAITING_CONFIRMATION) + items snapshot + first
   `order_status_history` row → `PaymentService.start` → Customer: the ordered lines leave `cart_items` (D8) →
   `after_commit`: `ORDER_PLACED` e-mail → commit. The DB `CHECK stock >= 0` is the last guard behind the row locks
   (B4 6-2).
4. Guest token: `secrets.token_urlsafe(32)`, SHA-256 hex into `guest_token_hash`; returned once in `order_token`;
   Customers get `null`. Guest e-mail link `/orders/{code}?token=…`; Customer link `/account/orders/{code}`. A guest
   e-mail that belongs to an account is still a guest order.
5. Idempotency (B5 1-5, B6 5-1, and the C4 gap of plan C4 section 10): scope `orders:{user_id | guest:<email>}`,
   key the UUID header. Before the commit, `save` (NX) a placeholder `{"pending_code": code}`; after the commit,
   `replace` it with the answer; on rollback, `forget`. A repeat that finds the full answer gets it; one that finds
   the placeholder looks the code up: order exists → rebuild `PlacedOrder` from it (`order_token: null`, the e-mail
   has the link); absent → the first attempt died before commit, forget and place again. The advisory lock makes two
   in-flight repeats run one after the other. `IdempotencyStore` gains `replace` (D6). `CartService.merge` moves its
   `save` after the commit (bounded double count instead of lost lines, D6).
6. `OrderAccessPolicy`: Customer must own the order; Staff and Admin get `FORBIDDEN` on `/orders*` (B5: Customer,
   Owner; admin routes come in C7); a guest token is compared in constant time against the hash; expiry only once a
   closing history row exists (`OrderRepository.closed_at`).
7. Order code: `yymmdd` (Vietnam date) + 4 digits of `nextval('core.order_code_seq') mod 10000`, 10 digits as B5
   8-2 (payOS integer `orderCode`); unique while fewer than 10,000 orders fall on a day; `OrderCodeGenerator` is pure
   and formats the number the repository fetched.
8. Cancel by buyer: `OrderStateMachine.transition(order, CANCELLED, BUYER)` → side effects `GIVE_BACK_STOCK`
   (locks the variants, `StockPolicy.give_back` with `ORDER_CANCELLED`), `REFUND_REQUIRED_IF_PAID` (no-op for COD
   UNPAID), history row with `actor_id` (null for a guest) and `note = reason`, `ORDER_CANCELLED` e-mail after
   commit. `can_cancel` in the detail = `can(order, CANCELLED, BUYER)`.
9. UC29: a COD order has no payment deadline, so nothing expires in C5. The table rows for `SYSTEM` (expiry, late
   payment) are in `TRANSITIONS` and tested; `find_expired_unpaid`, the scheduler and `PaymentService.reconcile`
   arrive with C6.
10. Hooks for C6: `payment_method` accepts `VIETQR` in the schema; `PaymentService.start` has the branch;
    `PaymentGateway` interface, `payments.gateway_ref/txn_id/paid_at`, `AWAITING_PAYMENT` rows and `Notifier`
    channel `mirra:payment:{code}` are named but unused.
11. No order event stream exists in B5 6-2 and the index document carries no stock, so C5 publishes only
    `email.send` jobs; ai_service reads orders over REST with the user's token (B5 2-4).
12. Guest `POST /orders` and `/tracking-link` go under the stricter per-IP limiter used for sign-in (D11); quote
    under the general limit. Unverified Customers may order (C4 rule 8).

## 4. OrderStateMachine (B6 3-3-1, every row; who may do which)

`TRANSITIONS: dict[(from, to), Rule(actors: frozenset[ActorKind], effects: tuple[SideEffect, ...])]`. `can` is a
lookup; `transition` returns the effects, `OrderService` runs them in the same transaction, then writes the history
row and queues `ORDER_STATUS_CHANGED` or `ORDER_CANCELLED`. Missing pair → `INVALID_TRANSITION`; for `BUYER` →
`CANNOT_CANCEL`.

| From → To | Actors | SideEffects |
| --- | --- | --- |
| (new) → AWAITING_PAYMENT / AWAITING_CONFIRMATION | BUYER | TAKE_STOCK, CREATE_PAYMENT, EMAIL_ORDER_PLACED |
| AWAITING_PAYMENT → AWAITING_CONFIRMATION | SYSTEM | MARK_PAID, NOTIFY_PAYMENT (C6) |
| AWAITING_PAYMENT → CANCELLED | BUYER, SYSTEM | GIVE_BACK_STOCK |
| AWAITING_CONFIRMATION → CONFIRMED | STAFF, ADMIN | REQUIRE_PHONE_CHECK (guest COD, C7) |
| AWAITING_CONFIRMATION → CANCELLED | BUYER, STAFF, ADMIN | GIVE_BACK_STOCK, REFUND_REQUIRED_IF_PAID |
| CONFIRMED → SHIPPING | STAFF, ADMIN | SAVE_TRACKING_NO |
| CONFIRMED → CANCELLED | ADMIN | GIVE_BACK_STOCK, REFUND_REQUIRED_IF_PAID |
| SHIPPING → DELIVERED | STAFF, ADMIN | COD_PAID |
| SHIPPING → CANCELLED | ADMIN | REFUND_REQUIRED_IF_PAID (no stock: B6 8) |
| SHIPPING → DELIVERY_FAILED | STAFF, ADMIN | (reason in note) |
| DELIVERY_FAILED → RETURNED | STAFF, ADMIN | GIVE_BACK_STOCK (RETURNED), REFUND_REQUIRED_IF_PAID |
| CANCELLED → AWAITING_CONFIRMATION | SYSTEM | RETAKE_STOCK_OR_REFUND (C6) |

C5 reaches only the first and the two BUYER cancels through the API; C6 and C7 add their callers without touching
the table.

## 5. web

| Screen | Content |
| --- | --- |
| S06, S04 | "Thanh toán (n)" with the selected lines → `/checkout`; "Mua ngay" sets the line and opens checkout with it selected |
| S07, M-Checkout `(shop)/checkout` | guest e-mail (hidden when signed in); address: Customer picks from the address book or fills a new one with "lưu vào sổ địa chỉ" (`POST /me/addresses`), guest fills province → ward → street, name, phone (C4 validation); payment: COD, VietQR shown disabled "sắp có" (D4); sticky summary from the quote (debounced on every change, fee "—" without a ward, free-shipping line); `problems` shown per line with "Cập nhật giỏ" (UC07.1); "Đặt hàng" sends the kept `Idempotency-Key` (new one only when the body changes); `PRICE_CHANGED` → re-quote and banner; `OUT_OF_STOCK` → mark the line; success → guest browser cart drops the ordered lines, Customer cart refetched → S09 |
| S09 `(shop)/checkout/success/[code]` | code, total, COD text, e-mail hint, link to S18 or S10 (answer kept in `sessionStorage` for the reload) |
| S10 `(shop)/orders/[code]` | reads `?token=`, keeps it per code in `sessionStorage`, sends `X-Order-Token`; detail as S18; `NOT_FOUND`/`ORDER_TOKEN_EXPIRED` → form "nhập email để gửi lại link" (D2) |
| S17 `(shop)/account/orders` | status tabs (all + 8), newest first, pagination, thumbnail, total, payment badge; account menu "Đơn của tôi" |
| S18 `(shop)/account/orders/[code]` | items, address, payment, timeline from `history`, "Hủy đơn" when `can_cancel` → dialog with reason chips + free text (D7) → `POST …/cancel`, refetch; otherwise UC10 1a text "liên hệ shop"; review button waits for C9 |

`lib/orders/{api,schemas}.ts`; status labels in `messages/*.json`; 390 px layouts; `lib/api` passes
`Idempotency-Key` and `X-Order-Token` headers.

## 6. ai_service

| Change | Why |
| --- | --- |
| Fake `order_summary`/`order_detail` gain the fields of section 2; history keys `created_at`, `note` (D5); `GET /orders?status=` filters | fake parity, one commit with core |
| `GetMyOrdersTool`: drop the `NOT_FOUND` fallback of commit 86f8ad3 | core serves `/orders` now; a 404 would hide a real error |
| `scripts/contract_core.py`: inserts the fixture orders (ids, codes, items, history, payments of `orders.json`) by SQL without touching stock | contract cases read them on the real core |
| `test_later_milestones.py`: the two C5 rows move to `tests/contract/test_orders.py` | as the cart did in C4 |

The fake routes only what ai_service calls (`GET /orders`, `GET /orders/{code}`, admin routes for C7); quote,
place, cancel and the guest header are not modelled.

## 7. Contract cases (fake and real)

| ID | Case |
| --- | --- |
| CON-13 | `GET /orders` of `cus_lan`: page shape, newest first, every summary field; `?status=DELIVERED` filters; `cus_new`: empty |
| CON-14 | `GET /orders/2611030002`: detail fields, items, history order; another customer's code → `NOT_FOUND`; no token → `UNAUTHENTICATED`; staff → `FORBIDDEN` |
| CON-15 | `GetMyOrdersTool.run` on both: 5 newest lines, one detail; `cus_new` → "Khách chưa có đơn hàng nào." |

## 8. Tests and commits

| ID | Checks |
| --- | --- |
| ORD-01 | migration 0008 up, down, up; CHECKs (status, reason, guest pair, quantity), indexes, sequence |
| ORD-02 | `DistanceTierStrategy`: B9 C1–C5, boundaries (10.0 km, 1000 g, 1001 g), settings read from the registry defaults |
| ORD-03 | `OrderStateMachine`: parametrised over all 8 × 8 × 4 (from, to, actor): allowed exactly the table; `CANNOT_CANCEL` vs `INVALID_TRANSITION`; effects per row |
| ORD-04 | `StockPolicy.take` exact, short (`InsufficientStock` names the line and `available`), two lines of one variant summed; `give_back` drafts; `OrderCodeGenerator` 10 digits, prefix, wrap; `OrderAccessPolicy` every branch |
| ORD-05 | quote API: problems per line, `INVALID_WARD`, `null` fee without a ward, free rules, hidden product |
| ORD-06 | place API: guest and Customer COD, snapshot, ledger rows, payment row, cart lines removed, e-mail job with link, token hash, every 409, `VIETQR` → `FEATURE_DISABLED`, duplicate lines refused, roles |
| ORD-07 | idempotency: same key same answer; commit failure then retry places; crash after commit (placeholder left) then retry answers the existing order; another buyer with the same key is not served; merge save-after-commit |
| ORD-08 | **concurrency**: 20 placements of the last 5 units from separate sessions (`asyncio.gather`) → exactly 5 succeed, stock 0, ledger sum −5, no negative stock, no deadlock; two buyers on two variants in opposite order |
| ORD-09 | list, detail, cancel: filter, pagination, ownership, guest token, 410 after `guest_link_days`, cancel gives stock back + ledger + mail, second cancel `CANNOT_CANCEL`, tracking-link rotation |
| ORD-10 | templates render for the three e-mails; worker end to end on Redis |
| ORD-20 | ai: fake parity, tool without fallback |
| WORD-01..06 | web: checkout form and quote flow, key reuse, error codes, S09, S17/S18 with cancel, S10 token and expired form, 390 px |
| E2E | `scripts/e2e_orders.py`: guest quote → order → e-mail in the outbox → link → cancel; customer order from the cart → S17/S18; two concurrent orders over the stock through the API; chat "đơn của tôi" on the real core with the scripted model |

Commits, each green: plan and ADR → `feat(core_api): add the orders, payments and inventory ledger tables` →
`feat(core_api): shipping fee, stock policy, order state machine and codes (domain)` → `feat(core_api): checkout
quote` → `feat(core_api): place cash-on-delivery orders idempotently with e-mails` → `feat(core_api): customer
order list, detail, cancel and guest tracking link` → `fix(core_api): save the merge answer after its commit` →
`feat(ai_service): orders of the fake core as the real one, contract cases` → `fix(ai_service): drop the no-orders
fallback` → `feat(web): checkout (S07) and order placed (S09)` → `feat(web): my orders and order detail (S17,
S18)` → `feat(web): guest order tracking (S10)` → E2E and progress.

## 9. Conflicts, gaps and decisions

Owner decides (most urgent first):

| ID | Question | Proposal |
| --- | --- | --- |
| D1 | `shipping.warehouse_location` is an approximate Hoàng Mai point (plan C2 D4); C5 is the first milestone whose numbers depend on it | owner gives lat/lng; seed default updated |
| D2 | UC09 1a and B2 UC09 `resendTrackingLink` have no B5 route and no B5 6-2 template | add `POST /orders/{code}/tracking-link {email}` 202 and template `ORDER_TRACKING_LINK` (ADR); else S10 shows only "liên hệ shop" |
| D3 | S07 has "ghi chú"; B4 `orders` has no note column | leave the field out in C5 (no deviation); ADR for `orders.note` if wanted |
| D4 | VIETQR before C6 | `FEATURE_DISABLED` 503; S07 shows the option disabled "sắp có" |
| D5 | Fake history uses `at`, `reason`; B4/B5 1-2 say `created_at`, `note`; summary and detail need fields the fake lacks | B4 names, extra fields of section 2, fake and fixtures follow; ADR like 0021 |
| D6 | C4 gap: an idempotent answer saved before the commit; B6 2 `IdempotencyStore` has only `get`/`save` | placeholder scheme (rule 5) with `replace`; merge saves after commit; note on the roadmap row about `IdempotencyStore` |
| D7 | UC10 "chọn lý do": no list anywhere | free text ≤ 255 (B4 `note`), web offers chips + "Khác" |
| D8 | Does placing an order empty the Customer's cart? (B1 5-1 "cập nhật giỏ") | ordered lines removed in the same transaction; guest lines by the web |
| D9 | Customer address in the body: B5 5-1 example sends fields, S07 suggests picking a saved one | fields only (snapshot); web copies from the address book, optional save |
| D10 | Staff and Admin on `/orders*` | `FORBIDDEN`, as the cart |
| D11 | Rate limit for guest ordering | the sign-in per-IP limiter on `POST /orders` and `/tracking-link` |
| D12 | `Idempotency-Key` optional or required on `POST /orders` | required (`VALIDATION_ERROR`); B5 1-5 says the web always sends it |

Resolved by this plan (in the ADR):

| Found | Proposal |
| --- | --- |
| B1 UC07 full spec lives in the SRS, not in the repo | follow B2 UC07, B5 5-1, B6 5-1 and the activity diagram B1 5-1 |
| B4 6-2 wants `UPDATE … WHERE stock >= qty`; B6 3-3 uses `lock_many` and `StockPolicy` | row locks ordered by id, `StockPolicy` mutates, DB CHECK as last guard |
| `OrderCodeGenerator` is `<<domain>>` (pure) but needs a counter | rule 7 |
| B6 `TRANSITIONS` has no "(new)" row as a pair | pairs `(None, AWAITING_*)` for BUYER so `place` uses the table |
| No order event in B5 6-2 | rule 11: none; REST with the user token |
| UC29 and COD | rule 9 |
| Quote with no stock should not 409 (UC07.1 shows changes) | `problems` list; 409 only on `POST /orders` |
| `order_token` cannot be answered twice (hash only) | retry answers `null`; e-mail carries the link |
| Fake has no headers for `X-Order-Token` | guest access tested in core only |
| Free shipping and the weight surcharge | rule 2 |
| `OrderSummary` for S17 needs an image | `thumbnail_url` of the first item, `item_count` |

## 10. Progress

2026-12-03: built, tested and pushed the same day (branch `feat/core-api-foundation`).

- core_api: migration 0008, the order domain (shipping tiers, StockPolicy, state machine, codes, access), quote,
  idempotent COD placement, list/detail/cancel/tracking-link, order e-mails, the merge save-after-commit. 1312
  tests; the 20-buyers-for-5-units test holds. Contract run on the real core: 214 cases, 105 of them real
  (CON-13..15 included).
- ai_service: fake orders with the real shapes (D5), contract cases, `get_my_orders` without the no-orders
  fallback. 1034 tests. Both stream consumers now wait out a Redis timeout instead of exiting (found when the
  workers died under the test load).
- web: /checkout, /checkout/success/[code], /account/orders, /account/orders/[code], /orders/[code]; "Thanh toán
  (n)" and "Mua ngay". 520 unit and 152 browser tests.
- Click tests on the real services (five agents, accounts `uitest7*`/`uitest8*@example.com`, orders 2612030001–9):
  guest order → e-mail → tracking link → cancel → resend link; Customer order from the bag with the address book
  → S17/S18 → cancel with a typed reason; out-of-stock refusal with "Cập nhật giỏ"; double click; 390 px flow with
  the summary bar and the chat launcher measured; validation; regression of the earlier screens; chat
  `get_my_orders` and the confirmation card with the folded lookups. All steps passed. Fixed from the findings:
  a double click sent two POST /orders (same order, but two requests) and the greeting kept "Thị".
- Not covered by a click test: PRICE_CHANGED (needs Staff to change a price, C8; covered by API and mocked
  browser tests), Staff/Admin on the order routes (API tests only), the idempotent retry after a network failure
  (mocked browser test and API tests), EN on the new pages beyond a key scan.
- Observed, left as is: guests see a console 401 from /auth/refresh on every page; the card swatches are 24 px
  tap targets; a message typed while the chat still connects stays in the box until the chat is ready.
