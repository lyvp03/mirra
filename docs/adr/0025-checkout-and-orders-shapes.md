# ADR 0025: checkout and order shapes the design leaves open (C5)

- Status: accepted (owner, 2026-12-03, "duyệt cả 12 điểm"). Plan `docs/plans/c5-checkout-orders.md` rev 1.
- Context: B1 `5-1`, `6-3`, `UC09`, `UC10`; B2 `UC07`, `UC09`; B4 `orders`, `6-2`; B5 `1-5`, `5-1`, `6-2`; B6 `2`,
  `3-3`, `3-3-1`, `5-1`; B8 S07, S10; ADR 0021 (cart shapes), ADR 0022 (warehouse point).

## Decisions

| ID | Decision |
| --- | --- |
| D1 | `shipping.warehouse_location` keeps the approximate Hoàng Mai point of ADR 0022 until the owner gives exact coordinates; the fee tests use the registry defaults. |
| D2 | UC09 1a gets a route: `POST /orders/{code}/tracking-link {email}` → 202 always; when the e-mail matches a guest order whose link is still valid, the token is rotated and the link mailed with a new template `ORDER_TRACKING_LINK`. |
| D3 | No `orders.note` column: S07's "ghi chú" field is left out in C5. |
| D4 | `payment_method = VIETQR` answers `FEATURE_DISABLED` 503 until C6; S07 shows the option disabled with "sắp có". |
| D5 | Order shapes follow B4 names: history rows are `{status, created_at, note}`; `OrderSummary` gains `id`, `subtotal`, `item_count`, `thumbnail_url`; `OrderDetail` adds the items, address with ward and province names, payment, history and `can_cancel`. The fake core and its fixtures follow the real core, as ADR 0021 did for the cart. |
| D6 | Idempotent placement: a placeholder `{"pending_code"}` is saved before the commit and replaced by the answer after it; a retry that finds the placeholder looks the order up (exists → the answer rebuilt with `order_token: null`; absent → placed again). `IdempotencyStore` gains `replace`. `CartService.merge` saves its answer after the commit (the C4 gap). |
| D7 | Cancel reason is free text of 1–255 characters stored in `order_status_history.note`; the web offers reason chips plus "Khác". |
| D8 | Placing an order removes the ordered lines from the Customer's `cart_items` in the same transaction; a guest's browser cart drops them on the web. |
| D9 | `POST /orders` carries the address fields (a snapshot), never an address id; the web copies them from the address book and may save a new one with `POST /me/addresses`. |
| D10 | Staff and Admin get `FORBIDDEN` on `/checkout/quote`'s order routes and `/orders*` (admin order routes come in C7). |
| D11 | Guest `POST /orders` and `/tracking-link` run under the stricter per-IP limiter of sign-in; the quote under the general limit. |
| D12 | `Idempotency-Key` is required on `POST /orders` (`VALIDATION_ERROR` without it). |

Resolved alongside (plan section 9, second table): row locks ordered by id with `StockPolicy` and the DB `CHECK stock
>= 0` as the last guard instead of B4 6-2's conditional UPDATE; `OrderCodeGenerator` stays pure and formats the number
the repository fetched from `core.order_code_seq` (`yymmdd` + 4 digits); the "(new)" transitions are rows of
`TRANSITIONS` keyed `(None, AWAITING_*)`; no order event stream (ai_service reads orders over REST with the user's
token); a COD order never expires (UC29 arrives with C6); the quote lists `problems` per line instead of a 409; a
retried placement cannot return the guest token again (the e-mail carries the link); free shipping zeroes the whole
fee including the weight surcharge, tiers inclusive on the upper bound.

## Consequences

- B5 gains one route and one e-mail template beyond the design; B4 gains no column.
- The web keeps one `Idempotency-Key` per checkout attempt and mints a new one only when the body changes.
- C6 reuses the `payments` table, `PaymentService.start`'s VIETQR branch and the `AWAITING_PAYMENT` rows without a
  schema change.
