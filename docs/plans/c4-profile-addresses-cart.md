# Plan: profile, addresses, cart, signed-in chat (roadmap C4, UC04, UC06, UC16, rev 2, 2026-12-02, approved)

Design: B1 `UC04`, `UC06`, `UC31` 4a, `6-2`, `6-3`; B2 `UC04`, `UC06`, `UC16`; B4 `users`, `addresses`,
`provinces-wards`, `cart-items`, `8-1`..`8-3`; B5 `1-5`, `2-3`, `2-4`, `3-1`, `3-2`, `5-2`, `7-1`, `7-2`; B6 `3-1`,
`3-3`, `5-3`; B7 `2-6`, `4-2`, `4-3`, `4-6`; B8 S04, S05, S06, S15, S16, S24, M-Cart, M-Chat; ADRs 0015–0020.
Class and method names follow B6. Needs C3 committed.

Owner decisions (2026-12-02): D1, the main session finds a public source for provinces and wards, checks counts
and licence, and the owner approves it before use; until then the test CSV. D2–D7 as proposed in section 9
(ADR 0021).

## 1. core_api

| Layer | Content |
| --- | --- |
| Database | 0005 `provinces`, `wards` (B4: codes as keys, `lat`, `lng` NOT NULL, no `id`); 0006 `addresses` (`id`, `user_id` cascade, `receiver_name`, `phone`, `ward_code` FK, `street`, `is_default`, `created_at`; UNIQUE `(user_id) WHERE is_default`; index `(user_id)`); 0007 `cart_items` (PK `user_id, variant_id`, both cascade, `quantity smallint` CHECK 1–10) |
| domain | `AddressBook` (limit 5, default rules of section 3), `CartRules` (quantity 1–10, merge sums capped at 10, increase beyond stock) |
| repositories | `AddressRepository` (`list_by_user`, `count_by_user`, `get_owned`, `clear_default`), `AdminUnitRepository` (provinces, wards of a province, `ward_in_province`), `CartItemRepository` (lines with variant and product, upsert, delete, `add_or_increase`) |
| services | `ProfileService` (`update_me`, `change_password`, `list_addresses`, `add_address`, `update_address`, `delete_address`); `AdminUnitService` (not in B6); `CartService` (`get`, `set_item`, `remove_item`, `merge`) pricing through `PricingService.of_products` inside its own unit of work and checking `status` (C2 section 9) |
| seed | `SeedService` loads the admin-unit CSV of section 4 (upsert by code; never deletes a unit; stops if a ward has no coordinate and its province none either) |

## 2. Endpoints (`/api/v1`; shapes the plan fixes, recorded in one ADR)

| Route | Body and answer |
| --- | --- |
| `PATCH /me` (Customer, Staff, Admin) | `{full_name?, phone?}`, rules of registration (C1); `phone: null` clears; e-mail fixed → `UserOut` |
| `POST /me/password` | `{current_password, new_password}` → 200 `TokenOut` + new refresh cookie (rule 3). Errors `INVALID_CREDENTIALS` 401, `WEAK_PASSWORD`, `LOGIN_TEMPORARILY_LOCKED` |
| `GET /me/addresses` (Customer) | `{items: [AddressOut]}`, default first, then newest. `AddressOut = {id, receiver_name, phone, province_code, province_name, ward_code, ward_name, street, is_default}` |
| `POST /me/addresses` | `{receiver_name 1–100, phone, province_code, ward_code, street 1–255, is_default?}` → 201. `ADDRESS_LIMIT_REACHED` 409, `INVALID_WARD` 422 (unknown, or not in the province) |
| `PATCH /me/addresses/{id}` | fields sent only; province and ward together; `is_default: true` makes it the default → `AddressOut`. Someone else's id: 404 |
| `DELETE /me/addresses/{id}` | 204 |
| `GET /provinces`, `GET /provinces/{code}/wards` (public) | `{items: [{code, name}]}` by name; unknown province 404; `Cache-Control: public, max-age=86400`; no coordinates |
| `GET /cart` (Customer) | `CartOut = {items: [CartLine], subtotal}`. `CartLine` = the fake's `variant_id, product_slug, product_name, color, size, quantity, unit_price, in_stock` plus `product_id, original_price, thumbnail_url, available, purchasable` |
| `PUT /cart/items/{variant_id}` | `{quantity}` sets, never adds (B7 4-6) → `CartOut`. `VALIDATION_ERROR` (outside 1–10), `NOT_FOUND`, `PRODUCT_UNAVAILABLE`, `OUT_OF_STOCK` (409) |
| `DELETE /cart/items/{variant_id}` | → `CartOut` (B6), also when the line is absent |
| `POST /cart/merge` | `{lines: [{variant_id, quantity 1–10}]}` (at most 50), optional `Idempotency-Key` → `CartOut` + `skipped: [{variant_id, reason}]` |

Cart fields: `unit_price` is the effective price now, `null` when not `purchasable` (product hidden or unpriced);
`subtotal` counts purchasable lines; `in_stock` = stock ≥ quantity; `available` = the stock when it is below the
quantity, else `null` (S06 "Chỉ còn 1", as ADR 0016); `thumbnail_url` = first image of the colour, else of the
product. Staff and Admin get 403 on cart and addresses (B5: Customer).

## 3. Behaviour the design leaves open

1. The first address becomes the default. Deleting the default makes the newest remaining one the default.
   `is_default: false` on the default is refused (`VALIDATION_ERROR`): UC04.3 wants exactly one.
2. Adding an address, and changing the default, lock the user row first (as C1 rule 9): two tabs cannot pass 5.
3. `/me/password` cannot tell which session is the current one: the refresh cookie only travels to `/auth`. It
   therefore ends every refresh token and set/reset link (C1 rules 3, 11) and opens a new session in the answer.
   Access tokens of other devices live out their 15 minutes. Wrong current passwords count in `LoginThrottle` for
   the account's e-mail, so the route cannot be used to guess.
4. `PUT` refuses a quantity above the stock only when it raises the line; lowering is always allowed, so a line
   left above the stock (cart reserves nothing, BR06) can be brought down. Stock 0: nothing can be added (UC06 1a).
5. Merge (UC06.3): request duplicates and existing lines are summed and capped at 10 (B1; `PUT` refuses above 10,
   B7 4-6); unknown or hidden variants are skipped and reported; out-of-stock lines are kept and warned about.
   The same `Idempotency-Key` within 24 hours answers the first result (core's `IdempotencyStore`).
6. Guest cart (web): `localStorage` `mirra.cart`, lines `{variant_id, product_slug, quantity}`, at most 50 lines and
   10 per line, shared by tabs through the storage event. It shows current prices and stock from
   `GET /products/{slug}` per distinct product (option A of section 9, D6); a line whose variant is gone is dropped.
7. Merge runs when the session becomes a signed-in Customer with a non-empty browser cart (sign-in, sign-in after
   registration, a tab restoring a session): one tab, under a Web Lock, with an `Idempotency-Key` kept beside the
   lines until success, then the browser cart is emptied. A failure keeps the lines for the next try. Staff and
   Admin: the browser cart is left alone and the cart button hidden. Sign-out: server cart stays, cache dropped.
8. Unverified Customers may use profile, addresses, cart and chat; BR19 limits try-on only.
9. Variant change in place (S06) is `PUT` of the new variant (summed with an existing line, capped) then `DELETE`.
10. Checkout selection (S06 checkboxes) lives in the browser; `Thanh toán` and `Mua ngay` stay hidden until C5.
11. Free-shipping line (S05, S06) uses the public `shipping.free_rules`: progress towards the rule without distance;
    the 30 km rule is named only, since distance is known at checkout.

## 4. Provinces and wards (roadmap D3)

To decide (ADR): **list and codes** (34 provinces, about 3,300 wards and communes since 1 July 2025); **coordinates**;
**licence and attribution**; **who fetches it**. Proposals, nothing downloaded:

| Part | Options | Proposal |
| --- | --- | --- |
| List, codes | (a) official list of administrative-unit codes in force since 1 July 2025 (Cục Thống kê / government gazette); (b) a community machine-readable copy, checked against (a) by counts | (a), or (b) only with a stated licence. Official texts are generally outside copyright (Law on IP art. 15): confirm in the ADR |
| Coordinates | (c) OpenStreetMap boundaries of the new wards → centroid (ODbL: attribution; share-alike if the derived table is published; coverage of the 2025 merger to be measured); (d) geocoding each name once (Nominatim policy discourages bulk); (e) 34 province centres, plus ward-level points for Hà Nội only | (c) where OSM has the new ward, else the province centre (B4 fallback); (e) as the floor: tiers ≤ 10 and 10–30 km (B1 6.3) only matter around the warehouse |
| Storage | one UTF-8 CSV in `core_api` (`level, code, province_code, name, lat, lng, coord_source`), about 3,400 rows, 200–300 KB; province centres only in the CSV (B4 `provinces` has no coordinates) | loaded by `core-seed`; `scripts/build_admin_units.py` turns the owner's downloads into the CSV; raw downloads not committed |

Before the data arrives everything is built against a small test CSV with codes no real unit uses (`99`, `99001`…),
marked as test data: tables, seed loader, endpoints, S16 and the E2E. Replacing it later wipes dev addresses only.
C5 (shipping fee) is the first milestone that needs the real coordinates.

## 5. web

| Screen | Content |
| --- | --- |
| Header, S05 | cart button with the count (S01 "số giỏ"); mini-cart drawer after adding ("Đã thêm …"), lines, subtotal, free-shipping line, "Xem giỏ hàng" |
| S04 | quantity stepper (1–10) and "Thêm vào giỏ"; `OUT_OF_STOCK` and the 10 cap shown by code |
| S06, M-Cart | `(shop)/cart`: select all, lines with photo, variant change, stepper, remove, remove selected, "Chỉ còn n" warning, not-sold line (remove only), empty state, summary of selected lines, guest hint, "Hỏi Mirra" opens the chat |
| S15 | `(shop)/account/profile`: name, phone, verified e-mail badge, change password (keeps the new session); account menu: Hồ sơ, Sổ địa chỉ, Đăng xuất (orders C5, try-on history C10 left out); guarded in the browser (ADR 0015) |
| S16 | `(shop)/account/addresses`: list, default badge, set default, edit and add form (province → ward select with search), delete with confirmation, limit message |
| S24, M-Chat signed in | Customer chat with the bearer token (refresh and retry once before the stream opens); newest open conversation from `GET /chat/conversations`, `CONVERSATION_CLOSED` starts a new one; limit 50/day; the guest chat is not carried over (dropped at sign-in, as today) |
| Confirm card | from `action.pending`: summary, countdown to `expires_at`, Hủy / Xác nhận → `/chat/actions/{id}/confirm` or `/reject`, streamed follow-up; states confirmed, failed, rejected, expired (`action.result`, `ACTION_EXPIRED`, `ACTION_ALREADY_DECIDED`, superseded by a new message); kept in storage per user until it expires, since messages do not carry it; a confirmed `add_to_cart` refreshes the cart |
| Outfit card (D3) | sets with items, prices, total, reason; "Thêm cả set" picks a size per item from the product detail and adds through the cart (UC31 4a, no UC16); "Thử cả set" waits for C10 |

`lib/api`: refresh-and-retry only on `UNAUTHENTICATED`, so `INVALID_CREDENTIALS` from `/me/password` does not sign
the user out. `open_tryon` cards link to the product page until C10. Texts in both message files; 390 px layouts.

## 6. ai_service

| Change | Why |
| --- | --- |
| Fake cart: new `CartLine` fields; hidden products as not purchasable; lowering above stock allowed; `DELETE` answers the cart | fake parity, one commit with core (`core_api/CLAUDE.md`) |
| `action.result` gains `ok` (D5) | a failed write is now known only by the text prefix "Không thực hiện được: " |
| `scripts/contract_core.py`: fixture users (ids, known password) and carts by SQL; contract fixture logs them in on the real target | cart cases need real tokens |
| Docs, `.env.example`: nothing new | chat, JWKS, internal API and `add_to_cart` already speak to core |

Stays fake or answers 404 on real core: `get_my_orders` (C5; the agent says it found no order, true before C5),
staff tools (C7, C9), try-on and webcam providers (track P). `add_to_cart` itself does not change.

## 7. Contract cases (fake and real)

| ID | Case |
| --- | --- |
| CON-07 | `GET /cart` of a fixture customer: lines compared with the fixture (price with promotion, `in_stock`); new customer: empty, subtotal 0 |
| CON-08 | `PUT` sets: 1 then 3 gives 3; answer is the cart; another customer's cart unchanged |
| CON-09 | `PUT` 0 and 11: `VALIDATION_ERROR`; unknown variant `NOT_FOUND`; hidden product `PRODUCT_UNAVAILABLE`; sold out `OUT_OF_STOCK` |
| CON-10 | no token `UNAUTHENTICATED`; staff token `FORBIDDEN` |
| CON-11 | `DELETE` removes, absent line still answers the cart |
| CON-12 | `AddToCartTool.run` on both: reads then sets the sum; fixture line at 10 plus 1 fails |

The two C4 rows of `test_later_milestones.py` move to the `core` fixture.

## 8. Tests and commits

| ID | Checks |
| --- | --- |
| PAC-01 | migrations 0005–0007 up, down, up; one default per user, quantity 1–10, cascades |
| PAC-02 | domain: address book, cart rules, merge sums and cap |
| PAC-03 | provinces and wards API, cache header; seed twice, fallback coordinates, missing ones stop it |
| PAC-04, 05 | `PATCH /me`; password change: wrong (throttled), weak, sessions and links ended, new pair works, old refresh not "reuse" |
| PAC-06 | addresses: CRUD, 5 with concurrent adds, `INVALID_WARD`, ownership, default rules incl. delete |
| PAC-07, 08 | cart: shape, prices, hidden, `available`, every `PUT` rule, roles; merge: sums, cap, skipped, key replay, 50 lines |
| PAC-20 | ai: fake parity, `action.result.ok` |
| WPAC-01..06 | web: browser cart and merge (once, lock, key, failure); S15; S16; S04 and S05; S06; signed-in chat and both cards |
| WPAC-07 | browser, desktop and 390 px (APIs mocked) |
| E2E | `scripts/e2e_cart.py`, no external call: guest cart, register, sign in, merged; addresses; chat on real core with the scripted chat model (`eval/fake_llm.py`): pending, confirm, line in `GET /cart`; reject; 10 + 1 fails |
| Demo (exit) | owner's keys: a signed-in customer asks, confirms the card, sees the line in S06 |

Commits, each green: plan, ADRs → admin units (test CSV) → profile and password → addresses → cart and merge →
fake parity and contract cases → `action.result.ok` → web 401 rule and S15 → S16 → cart store, S04, S05, header →
S06 → signed-in chat and cards → real admin units (D1) → E2E and progress.

## 9. Conflicts, gaps and decisions

Owner decides (most urgent first):

| ID | Question | Proposal |
| --- | --- | --- |
| D1 | Provinces and wards data (roadmap D3): source, licence, coordinates, who downloads | section 4; build on the test CSV meanwhile; needed before C5 |
| D2 | Signed-in chat opens "to signed-in users" (2026-12-01), but Staff and Admin tools reach core only in C7, C9 | Customer only in C4; Staff and Admin with C7 |
| D3 | Customer chat brings `suggest_outfit` cards (UC31, roadmap C10) into C4 | render them in C4 with "Thêm cả set"; "Thử cả set" in C10 |
| D4 | S06 "Chỉ còn n" and merge reports need fields B5 lacks | `available`, `purchasable`, `skipped`, optional merge `Idempotency-Key`; ADR like 0016 |
| D5 | `action.result` has no success flag (B5 5-2) | add `ok`; ADR |
| D6 | Guest cart needs current prices: no public cart endpoint in B5 | A: product details per product (no change); B: public `POST /cart/preview` (ADR). Proposal A |
| D7 | S15 shows height and weight "for size advice"; not in B4 `users` or B5 `/me` | leave out; the assistant asks in chat |

Resolved by this plan (one ADR for the shapes):

| Found | Proposal |
| --- | --- |
| B2 UC06.1 caps with `min(qty, 10)`; B7 4-6 and the fake refuse above 10; B5 7-1 has no cart code | `PUT` refuses with `VALIDATION_ERROR`; merge caps |
| Fake refuses any quantity above stock, lowering too; S06 keeps such a line | rule 4; fake follows |
| B5 has no set-default route; B6 `ProfileService` none; B6 has no class for `/provinces` | `PATCH is_default`; `AdminUnitService` |
| `/me/password` answer unspecified; current session unknown to core | rule 3 |
| Web refreshes on any 401, also `INVALID_CREDENTIALS` | retry on `UNAUTHENTICATED` only |
| S24 confirm card shows product, colour and size, quantity; `action.pending` has `summary` only | show `summary` |
| Pending action absent from `GET .../messages`; lost on reload | web keeps it until `expires_at`; 409 on a decided one |
| S06 selection, `Mua ngay`, `Thanh toán`; S15 "Đơn của tôi", "Lịch sử thử đồ" | browser-side selection; buttons and links with their milestone |
| S06 variant change in place has no route | rule 9 |
| B4 fallback to the province centre, but `provinces` has no coordinates | centres only in the CSV |
| `open_tryon` and the try-on button have no screen before C10 | link to the product page |
| S15 promises account deletion "qua chat Mirra"; no tool does it | keep the e-mail route only in the text |
| Exit needs the chat keys (as C3 D5) and CI is still red (C2 D1) | owner runs the demo; contract tests on the owner's machine |

## 10. Progress

2026-12-02: built and committed on the owner's machine (not pushed, so CI has not run).

- core_api: tables, the approved provinces and wards (ADR 0022), profile and password change, address book, cart
  and merge. 539 tests. Contract run against the real core: 190 cases, 92 of them on the real core, all green.
- ai_service: fake cart as core, `action.result.ok`, customer-only chat, contract cases for the cart. 947 tests.
- web: S04 add to cart, S05, S06, S15, S16, customer chat with confirmation and outfit cards, `?next=` on sign-in,
  refresh only on UNAUTHENTICATED. 458 unit and 130 browser tests.
- Open: a click test of the new flows against the real services is running; CI red (C2 D1).
- Known gap, for C5 to look at: the merge saves its idempotent answer before the commit under the user lock; a
  process dying between the two would make a retry with the same key answer without merging.


2026-12-03: click tests of the real services done (three agents, accounts `uitest*@example.com` only).

- Cart (guest, merge on sign-in, quantities, stock warnings, a phone): all steps pass. Profile and address book:
  36 of 36 steps. Signed-in chat (register, verify, Bearer, confirmation card add, reject, card kept across a
  reload, outfit sets with "Thêm cả set", phone, EN): all steps pass with 4 of the 5 allowed messages.
- Fixed from the findings: the chat button over the cart total on phones and over the street field, the address
  book after ADDRESS_LIMIT_REACHED, the EN empty-bag text. Added on the owner's request: the product card shows
  its colour swatches and, on hover, the sizes with a quick add (commit `3822c98`). 473 unit and 136 browser
  tests.
- Decided from the findings (ADR 0024): `get_cart` read tool for Customers; products cards that precede a
  confirmation card in the same turn render collapsed.
- Seen, not changed: the size box on an outfit set preselects the variant the assistant chose; "Đã thêm cả set" is
  not kept across a reload (consistent with decided cards); some seed products share a photo.
