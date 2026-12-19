# Plan: staff operations (roadmap C7, UC19, UC20, UC23, rev 1, 2026-12-04, approved by default)

Design: B1 `UC19`, `UC20`, `UC23`, `2-5`, `2-6`, `1-1`; B2 `UC19`, `UC20`, `UC23`, `8-3`; B4 `orders`,
`order-status-history`, `payments`, `inventory-ledger`, `product-variants`, `7`, `8-1`; B5 `1-3`, `1-5`, `2-4`, `2-6`,
`3-3` (`/admin/orders*`, `/admin/inventory*`), `3-4` (`/admin/refunds`, `/admin/payments/{id}/refund`), `4-2`, `6-2`
(`ORDER_STATUS_CHANGED`, `REFUNDED`), `7-1` (`INVALID_TRANSITION`, `PHONE_CHECK_REQUIRED`, `INVALID_QUANTITY`), `7-2`
(`inventory.low_stock_threshold`); B6 `3-3` (`OrderService.staff_transition`, `PaymentService.list_refund_required/
record_refund`, `InventoryService`, `OrderRepository.search`), `3-3-1`, `8`; B7 `4-2`, `4-4`, `4-6`; B8 screen list (A01,
A02, A05, A06; "Staff/Admin chỉ desktop"), component library (AdminSidebar, DataTable, StatCard); B3 `2-4`, `3-4`; B9
E1–E3, H3; ADRs 0015, 0025, 0026. Needs C5 and C6 committed.

Owner decisions (2026-12-04): the owner asked to continue with C7 and split the work; D1–D12 of section 9 are adopted
as proposed and recorded in ADR 0027, open to the owner's veto.

## 1. core_api

| Layer | Content |
| --- | --- |
| Database | No migration: B4 4.11–4.15 are complete (`tracking_no`, `refund_txn_ref`, `refunded_at`, ledger `RECEIVE`/`ADJUST`, `actor_id` everywhere). Indexes stay B4 8-1 (D6) |
| domain (`domain/orders.py`) | `StaffAction` (CONFIRM, SHIP, DELIVER, CANCEL, DELIVERY_FAILED, RETURN) with `ACTION_TARGET`; `TransitionCmd(tracking_no, reason, phone_call_checked)`; `OrderFilter(status, payment_status, payment_method, date_from, date_to, q)`; `actor_kind(role)`; `allowed_actions(status, actor)` (a lookup over `TRANSITIONS`, feeds A02's buttons); `needs_phone_check(order_is_guest, method, cmd)` (BR13: guest + COD + not checked); `NOTE_PHONE_CHECKED = "Đã gọi xác nhận khách"` (D1); `TRANSITIONS` unchanged |
| domain (`domain/inventory.py`) | `StockPolicy.adjust` (RECEIVE/ADJUST, never below zero → `InsufficientStock` → `INVALID_QUANTITY`), `is_low`; `AdjustCmd`, `StockFilter(q, category, low_stock)` |
| repositories | `OrderRepository.search(f, page, size)` (join `payments`; `q` → code prefix, phone prefix, guest or account e-mail; newest first); `history_with_actors(order_id)`; `PaymentRepository.list_refund_required(page, size)` (oldest `paid_at` first), `get_locked(payment_id)`; `LedgerRepository.list(variant_id, start, end, page, size)`; `VariantRepository.stock_rows(f, threshold, page, size)` (join products, categories; `low_stock` → `stock <= threshold`; order `stock, sku`) |
| services | `services/transitions.py`: `TransitionRunner.run(uow, order, to, actor, actor_id, note, cmd=None)` runs every effect of the table for every actor (REQUIRE_PHONE_CHECK, GIVE_BACK_STOCK, GIVE_BACK_STOCK_RETURNED, REFUND_REQUIRED_IF_PAID, SAVE_TRACKING_NO, COD_PAID, RETAKE_STOCK_OR_REFUND); `transition_system` keeps its signature for C6 callers. `OrderService.staff_transition(id, action, actor, cmd) -> AdminOrderDetail` (rule 1), `search`, `get_admin`. `PaymentService.list_refund_required`, `record_refund(payment_id, ref, note, actor)` (rule 6). New `InventoryService`: `list_stock`, `adjust(cmd, actor)`, `ledger` |
| api | `api/admin_orders.py` (`/admin/orders*`, Staff and Admin), `api/admin_inventory.py` (`/admin/inventory*`, Staff and Admin), `api/admin_refunds.py` (`/admin/refunds`, `/admin/payments/{id}/refund`, Admin). `schemas/admin.py`. General per-IP limiter (ai_service's calls carry `X-Service-Key`, ADR 0018) |
| adapters, worker | template `refunded.html` and `SUBJECTS[REFUNDED]` ("Mirra đã hoàn tiền đơn hàng của bạn"); `order_status_changed.html` reused with `status_label`, `tracking_no`, `note`; `order_cancelled.html` reused with `reason` |

## 2. Endpoints (`/api/v1`; shapes this plan fixes, matching the fake where it already defines them)

| Route | Body and answer |
| --- | --- |
| `GET /admin/orders` (Staff) | `?status=&payment_status=&payment_method=&from=YYYY-MM-DD&to=&q=&page=&page_size=` → B5 1-3 page of `AdminOrderSummary = OrderSummary + {receiver_name, receiver_phone, email, is_guest, phone_call_checked}`, newest first; `from`/`to` are Vietnam days; `q` ≤ 100 chars matches code prefix, phone prefix or e-mail; `payment_status`, `payment_method` are the UC20.1 filters B5 omits (D5) |
| `GET /admin/orders/{id}` (Staff) | `AdminOrderDetail = AdminOrderSummary + OrderDetail fields + {payment: {method, status, amount, paid_at, gateway_ref, txn_id, refund_txn_ref, refunded_at, id}, history: [{status, created_at, note, actor: {id, full_name, role} \| null}], actions: [StaffAction...]}`; `actions` = `allowed_actions(status, actor_kind(caller))`. Unknown id → `NOT_FOUND` |
| `POST /admin/orders/{id}/confirm` (Staff) | `{phone_call_checked?: bool = false}` → 200 `AdminOrderDetail`. Guest COD without `true` → `PHONE_CHECK_REQUIRED` 409 |
| `POST /admin/orders/{id}/ship` (Staff) | `{tracking_no?: 1–50 chars, trimmed}` (optional, D3) → 200 |
| `POST /admin/orders/{id}/deliver` (Staff) | `{}` → 200; COD → payment `PAID`, `paid_at = now` |
| `POST /admin/orders/{id}/delivery-failed` (Staff) | `{reason: 1–255}` → 200; reason into `history.note` |
| `POST /admin/orders/{id}/return` (Staff) | `{}` → 200; stock back with reason `RETURNED`, paid → `REFUND_REQUIRED` |
| `POST /admin/orders/{id}/cancel` (Staff / Admin) | `{reason: 1–255}` → 200; Staff from AWAITING_CONFIRMATION only, Admin also from CONFIRMED and SHIPPING; a pair not in the table → `INVALID_TRANSITION` 409 (D2). Every action: a Customer → `FORBIDDEN`; a missing required field → `VALIDATION_ERROR` |
| `GET /admin/inventory` (Staff) | `?q=&category=&low_stock=true&page=&page_size=` → page of `StockRow = {variant_id, sku, product_name, color, size, stock, product_id, product_slug, low_stock, product_status}`; sorted `stock, sku` |
| `POST /admin/inventory/adjustments` (Staff) | `{variant_id, delta ≠ 0, reason: RECEIVE \| ADJUST, note}` → 201 `StockRow`; RECEIVE needs `delta > 0`; `note` required for ADJUST (D11); below zero → `INVALID_QUANTITY` 409 with `extensions.stock`; unknown variant → `NOT_FOUND` |
| `GET /admin/inventory/ledger` (Staff) | `?variant_id=&from=&to=&page=&page_size=` → page of `LedgerRow = {id, created_at, variant_id, sku, delta, reason, order_id, order_code, actor: {id, full_name} \| null, note}` newest first; without `variant_id` the rows of every variant (2026-12-19: the menu entry "Sổ kho" names none) |
| `GET /admin/refunds` (Admin) | page of `RefundRow = {payment_id, order_id, order_code, method, status, amount, paid_at, email, receiver_name, order_status, refund_txn_ref, refunded_at}`, `status = REFUND_REQUIRED` by default, oldest first; `?status=REFUNDED` shows the done ones (D8) |
| `POST /admin/payments/{id}/refund` (Admin) | `{refund_txn_ref: 1–100, note?: ≤ 255}` → 200 `RefundRow`; payment not `REFUND_REQUIRED` → `INVALID_TRANSITION` 409 (D7) |
| `GET /admin/reports/summary` | Not in C7 (C9) |

## 3. Behaviour the design leaves open

1. `staff_transition` is one unit of work: `get_locked(id)` → `actor_kind(actor.role)` → `OrderStateMachine.transition`
   (`INVALID_TRANSITION`) → payment row `FOR UPDATE` → `TransitionRunner.run` with `actor_id`, `note` = reason or
   `NOTE_PHONE_CHECKED` → `after_commit`: e-mail (rule 3) and, for a VietQR cancel while a link is open,
   `cancel_link_quietly` → commit → re-read `AdminOrderDetail`.
2. BR13: only a guest COD order needs the tick; `phone_call_checked` is derived: `true` iff a `CONFIRMED` history row
   carries `NOTE_PHONE_CHECKED` (no column, D1). The tick is accepted and recorded on any confirm.
3. E-mails: CONFIRMED, SHIPPING (with `tracking_no`), DELIVERED, DELIVERY_FAILED (reason as `note`), RETURNED →
   `ORDER_STATUS_CHANGED` with a Vietnamese `status_label`; CANCELLED → `ORDER_CANCELLED` with `reason`; REFUNDED →
   `REFUNDED`. Links use `order_link(web_url, order, None)`.
4. Admin cancel of SHIPPING (B6 8): no stock back. RETURN gives stock back with reason `RETURNED`. All cancels and
   returns of a `PAID` payment → `REFUND_REQUIRED`; COD `UNPAID` stays `UNPAID`.
5. `InventoryService.adjust`: `lock_many([variant_id])` → `StockPolicy.adjust` → ledger row → commit → `StockRow`. No
   event is published (rule 7).
6. `record_refund`: `get_locked(payment_id)` → status must be `REFUND_REQUIRED` → `REFUNDED`, `refund_txn_ref`,
   `refunded_at = now` → `after_commit` `REFUNDED` e-mail. `note` is mailed and logged, not stored (D7). The order's
   status does not change and no history row is written.
7. No event to ai_service: B5 6-2 has no stock or order event; availability is read live (D9).
8. Audit: every staff transition writes `order_status_history.actor_id`; every stock change writes
   `inventory_ledger.actor_id`. The admin history shows `actor` names; the Customer's history keeps `{status,
   created_at, note}`.
9. Concurrency: every staff action, the webhook, the expiry job and the buyer cancel lock the order row first; the
   loser gets `INVALID_TRANSITION`/`CANNOT_CANCEL` or `DUPLICATE`. Stock rows are locked in id order.
10. Pagination: B5 1-3, `page_size ≤ 100`. General per-IP limiter only.
11. Dates: `from`/`to` are inclusive Vietnam days converted to UTC bounds in the service.

## 4. Staff transition table (B6 3-3-1)

| Action | From → To | Actors | Required input | Side effects | Mail |
| --- | --- | --- | --- | --- | --- |
| confirm | AWAITING_CONFIRMATION → CONFIRMED | STAFF, ADMIN | `phone_call_checked = true` for guest COD | REQUIRE_PHONE_CHECK; note `NOTE_PHONE_CHECKED` when ticked | ORDER_STATUS_CHANGED "Đã xác nhận" |
| ship | CONFIRMED → SHIPPING | STAFF, ADMIN | `tracking_no` optional | SAVE_TRACKING_NO | ORDER_STATUS_CHANGED "Đang giao" + tracking |
| deliver | SHIPPING → DELIVERED | STAFF, ADMIN | none | COD_PAID | ORDER_STATUS_CHANGED "Đã giao" |
| delivery-failed | SHIPPING → DELIVERY_FAILED | STAFF, ADMIN | `reason` | note = reason | ORDER_STATUS_CHANGED "Giao thất bại" + note |
| return | DELIVERY_FAILED → RETURNED | STAFF, ADMIN | none | GIVE_BACK_STOCK_RETURNED, REFUND_REQUIRED_IF_PAID | ORDER_STATUS_CHANGED "Đã hoàn hàng" |
| cancel | AWAITING_CONFIRMATION → CANCELLED | STAFF, ADMIN | `reason` | GIVE_BACK_STOCK, REFUND_REQUIRED_IF_PAID, VietQR `cancel_link` | ORDER_CANCELLED + reason |
| cancel | CONFIRMED → CANCELLED | ADMIN | `reason` | GIVE_BACK_STOCK, REFUND_REQUIRED_IF_PAID | ORDER_CANCELLED |
| cancel | SHIPPING → CANCELLED | ADMIN | `reason` | REFUND_REQUIRED_IF_PAID only (B6 8) | ORDER_CANCELLED |
| any other pair | — | — | — | `INVALID_TRANSITION` 409 (D2) | — |
| record refund | payment REFUND_REQUIRED → REFUNDED | ADMIN | `refund_txn_ref` | `refunded_at`; order untouched | REFUNDED |

## 5. web (A-screens; desktop only, minimum 1024 px, tables scroll sideways, D12)

| Screen | Content |
| --- | --- |
| Shell `(admin)/admin/layout.tsx`, `components/admin/admin-frame.tsx` | Guard in the browser after the session is restored (ADR 0015): guest → sign-in with `next`; CUSTOMER → `/` with a notice; STAFF/ADMIN → `AdminSidebar` (Đơn hàng, Hoàn tiền [Admin], Tồn kho, Sổ kho), user name and role, sign-out; no shop header, promo bar or chat launcher (D10). `messages/*.json` gain an `admin` namespace |
| A01 `/admin/orders` | `DataTable`: code, time, customer (name, phone, guest badge), items, total, payment chip, status chip, tracking; filters in the URL: status tabs, payment status, method, from/to, search; pagination; row → A02 |
| A02 `/admin/orders/[id]` | Header with code, status, buttons from `actions`; items, address, payment block; timeline with actor and note; dialogs: confirm (checkbox "Đã gọi xác nhận khách" required for guest COD), ship (tracking optional), deliver, delivery-failed (reason), return, cancel (reason; a banner when `payment.status = PAID`); refund card for Admin when `REFUND_REQUIRED`; errors by code (`PHONE_CHECK_REQUIRED`, `INVALID_TRANSITION` → refetch) |
| `/admin/refunds` (D8) | Table of `RefundRow` with the refund dialog; tab "Đã hoàn" |
| A05 `/admin/inventory` | Table with low-stock rows marked, `StatCard` "SKU sắp hết: n", filters (search, category, "chỉ hàng sắp hết"); "Nhập / điều chỉnh" drawer: reason, delta, note; `INVALID_QUANTITY` shown with the stock |
| A06 `/admin/inventory/ledger?variant_id=` | From A05's row; period filter; rows: time, delta, reason, order code link, actor, note |
| `lib/admin/{api,schemas}.ts` | zod schemas of section 2; queries invalidated after an action |

## 6. ai_service

| Change | Why |
| --- | --- |
| Fake `admin_detail` gains `actions`, `payment.{gateway_ref, txn_id, refund_txn_ref, refunded_at, id}`, `history[].actor`; `admin_orders` accepts `payment_status`, `payment_method`, `from`, `to`; `inventory` rows gain `product_id`, `product_slug`, `low_stock`, `product_status`; `transition` stores the phone tick as the history note and derives `phone_call_checked`; new fake routes `GET /admin/inventory/ledger`, `POST /admin/inventory/adjustments`, `GET /admin/refunds`, `POST /admin/payments/{id}/refund` | fake parity, one commit with core |
| Tools unchanged in shape: `list_orders`, `update_order_status` (hyphenated actions, bodies of `_body`), `low_stock` | B7 4-4, 4-6 |
| `tests/contract/test_later_milestones.py`: the C7 rows move to `tests/contract/test_staff.py` (CON-17..20) | as C4, C5 |

## 7. Contract cases (fake and real)

| ID | Case |
| --- | --- |
| CON-17 | `GET /admin/orders` as staff: page shape, newest first, every `AdminOrderSummary` field; `?status=`, `?q=` by phone and by e-mail; a Customer → `FORBIDDEN` |
| CON-18 | `GET /admin/orders/{id}` of a guest COD order: `is_guest`, `phone_call_checked false`, `actions` for staff; of a CONFIRMED PAID order: `actions` = [ship] for staff, [ship, cancel] for admin; payment has `gateway_ref`, `txn_id`, `paid_at` |
| CON-19 | confirm without the tick → `PHONE_CHECK_REQUIRED`; with it → `CONFIRMED`, `phone_call_checked true`; a second confirm → `INVALID_TRANSITION`; staff cancel of a CONFIRMED order → `INVALID_TRANSITION`, admin → `CANCELLED` and `REFUND_REQUIRED` |
| CON-20 | `GET /admin/inventory?low_stock=true`: page shape, every row `stock ≤` threshold, sorted; the three staff tools `.run` on both give the same lines |

## 8. Tests and commits

| ID | Checks |
| --- | --- |
| STF-01 | domain: `ACTION_TARGET`, `allowed_actions` for every (status, actor), `actor_kind` refuses CUSTOMER, `needs_phone_check`, `StockPolicy.adjust` bounds |
| STF-02 | `TransitionRunner`: every STAFF/ADMIN row on a seeded order: status, history row with `actor_id` and note, ledger and stock, payment, e-mail rendered; the SYSTEM rows of C6 still pass |
| STF-03 | API `/admin/orders`: filters, pagination, detail and `actions` per role; Customer → `FORBIDDEN`; no token → `UNAUTHENTICATED`; unknown id → `NOT_FOUND` |
| STF-04 | API actions: each of the six, required fields, `PHONE_CHECK_REQUIRED` for guest COD only, tracking optional, Staff on an Admin row → `INVALID_TRANSITION`, Customer → `FORBIDDEN`, B9 E1/E2, VietQR cancel calls `cancel_link` |
| STF-05 | **concurrency**: confirm vs buyer cancel, admin cancel vs webhook PAID, return vs adjustment on one variant, two confirms: one winner, consistent stock and payment |
| STF-06 | refunds: list order, `record_refund` → `REFUNDED` with ref and time, `REFUNDED` mail (B9 E3); second call → `INVALID_TRANSITION`; Staff → `FORBIDDEN` |
| STF-07 | inventory: list filters and sort, `low_stock` flag follows the setting; adjust with ledger row and `actor_id`; below zero → `INVALID_QUANTITY`; concurrent adjustments; ledger page |
| STF-20 | ai: fake parity for every shape of section 2; CON-17..20; tools on the fake |
| WADM-01..05 | web (mocked core): guard, A01 filters and URL state, A02 buttons from `actions` and each dialog, refund card and `/admin/refunds`, A05 drawer, A06 |
| E2E | `scripts/e2e_staff.py`: guest COD order → confirm refused without the tick → confirmed → shipped (mail has the tracking) → delivered (payment PAID); VietQR paid order → admin cancel → refund list → recorded → mail; delivery failed → returned → stock back; adjust to zero then one more refused; staff chat on the real core |

Commits, each green: plan and ADR 0027 → `refactor(core_api): one TransitionRunner for every actor` → `feat(core_api):
staff order list, detail and the six transitions` → `feat(core_api): refund list and recording with the REFUNDED
e-mail` → `feat(core_api): stock list, adjustments and ledger` → `feat(ai_service): staff routes of the fake core as
the real one, contract cases` → `feat(web): admin shell with the role guard` → `feat(web): staff order list and
detail with actions` → `feat(web): refunds` → `feat(web): inventory and ledger` → E2E and progress.

## 9. Conflicts, gaps and decisions (adopted as proposed; ADR 0027)

| ID | Question | Decision |
| --- | --- | --- |
| D1 | `phone_call_checked` has no column in B4 `orders` | Derived from the `CONFIRMED` history row's note `NOTE_PHONE_CHECKED`; no column |
| D2 | B2 UC23 answers `CANNOT_CANCEL` to an Admin cancel of a DELIVERED order; B6 3-3-1 and the fake say `INVALID_TRANSITION` | `INVALID_TRANSITION` for Staff and Admin; `CANNOT_CANCEL` for buyers only |
| D3 | `tracking_no`: B1 UC20.3 optional, B7 4-6 makes the tool require it | Optional at the API; the tool keeps asking; A02 lets the field be empty |
| D4 | B6 types `list_refund_required` as `Page<PaymentOut>` (the S08 shape) | `RefundRow` of section 2 |
| D5 | UC20.1 filters by payment status and method; B5 3-3 lists only `status, from, to, q` | Optional `payment_status`, `payment_method` added |
| D6 | `q` on phone and e-mail has no index | None in C7; revisit at C11 |
| D7 | Refund `note` has no column | Mailed and logged, not stored; refusal is `INVALID_TRANSITION` |
| D8 | B1 UC23 wants a "Cần hoàn tiền" list; B8 has no A-screen for it | Route `/admin/refunds`, Admin only |
| D9 | Stock changes and ai_service | No event; availability read live |
| D10 | Admin shell: B8 mockups on a canvas; component names only | Built from the tokens and the component names; desktop only; no chat launcher in the admin shell |
| D11 | Adjustment note | Required for ADJUST, optional for RECEIVE |
| D12 | Admin minimum width | 1024 px, tables scroll sideways; no mobile tests |

Resolved by this plan: `actions` in `AdminOrderDetail`; `history[].actor` for staff only; `StockRow`/`LedgerRow`
fields beyond the fake; Vietnam-day date filters; the `REFUNDED` subject and params; `SystemTransitions` renamed
`TransitionRunner`; `sales_report` stays in C9.

## 10. Progress

2026-12-04: built, tested and pushed (branch `feat/core-api-foundation`).

- core_api (`fdd3a28`^): staff order list and detail with `actions`, the six transitions with the phone check, optional
  tracking, stock and ledger, COD paid on delivery and refunds due; refunds list and recording with the REFUNDED
  e-mail; inventory list, adjustments and ledger. 1444 tests.
- ai_service (`fdd3a28`): fake parity for every admin shape, CON-17..20 with mutable fixture orders; contract run on
  the real core: 143 real cases, 0 failed. Seven mismatches were reconciled by the plan: the phone-check note text,
  the line order behind thumbnails, a stray `threshold` key, the stock of the variants outside the fixtures, the
  ledger actor shape and the note rule of adjustments (D11). 1101 tests.
- web (`d5d536e`): admin shell with the role guard, order list and detail with the actions, refunds, inventory and
  ledger. 594 unit tests; Playwright 166 + the 5 admin cases on desktop.
- Not done: click tests of the admin screens on the real services need an Admin login, which the assistant may not
  create (owner-todo row 8). Staff-only refusals are covered by the API tests (no Staff account can be made before
  C9's invitations).
- 2026-12-19: the admin screens were click-tested with a real Admin; findings and fixes in
  `docs/evidence/click-tests/README.md`.
