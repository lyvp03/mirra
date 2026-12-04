# ADR 0026: VietQR payment through payOS, the fake gateway and the shapes the design leaves open (C6)

- Status: accepted (owner, 2026-12-03, "duyệt cả"). Plan `docs/plans/c6-vietqr-payment.md` rev 1.
- Context: B1 `5-1`, `UC29`; B2 `UC08`, `UC29`; B4 `payments`; B5 `2-5`, `3-2`, `5-1`, `6-2`, `6-3`, `7-1`, `7-2`,
  `8-2`; B6 `3-3`, `3-3-1`, `3-5`, `5-1`, `5-2`; B8 S08; ADR 0025 (C5 hooks).

## Decisions

| ID | Decision |
| --- | --- |
| D1 | `PAYMENT_GATEWAY=fake\|payos`, default `fake`: a deterministic `FakePaymentGateway` (QR payload, account, Redis-backed "paid" state, dev endpoints to pay and to expire) carries development, tests and the demo until the owner has a payOS account (roadmap D2). `prod` with `payos` and no keys refuses to start; `prod` with `fake` warns. |
| D2 | payOS facts the design abstracts (signature strings, `expiredAt` unit, description limits, duplicate `orderCode`, confirm-webhook call, payment page URL) are implemented as read from payos.vn on 2026-12-03, marked `[payOS: verify]` in code and plan, and re-checked on the first live run; findings are appended here. |
| D3 | A failed link creation does not fail the order: `POST /orders` answers 201 with `payment.link_error = PAYMENT_GATEWAY_ERROR` and null link fields (B5 5-1 said 502, which would lose a guest's `order_token`). `GET /orders/{code}/payment` re-creates the link and answers 502 only when that fails too. |
| D4 | "Đổi sang COD" of B8 S08 is not offered in C6; the buyer cancels and orders again as COD. |
| D5 | payOS return and cancel URLs are `{web}/checkout/payment/{code}?from=payos`; S08 waits for the status stream and never trusts the redirect. |
| D6 | The QR is drawn in the browser with the `qrcode` package (SVG); `checkout_url` is the fallback. |
| D7 | A webhook whose amount differs from the payment row is refused 400 `VALIDATION_ERROR` (field `data.amount`), nothing written, logged at error. |
| D8 | The webhook route runs under the general per-IP limiter only; the signature is its authentication (B5 2-5). |
| D9 | A payment that arrives after the order was cancelled reopens the order automatically when the stock can be taken again, else the payment becomes `REFUND_REQUIRED` (B6 3-3-1 last row); the buyer gets the `LATE_PAYMENT` e-mail in both cases. |
| D10 | The expiry job is switched by `ORDER_EXPIRY_ENABLED` (default on); the contract and e2e scripts run the worker with it off so fixture order 2611030001 survives. |
| D11 | The payOS description is the 10-digit order code (B5 8-2); should the owner's account be unlinked (9-character limit), the last 9 digits are used and this ADR says so. |
| D12 | History notes written by the system are Vietnamese constants: "Quá hạn thanh toán", "Thanh toán đến muộn, mở lại đơn", "Đã nhận thanh toán khi đối soát" (S18 shows `note`). |
| D13 | The QR string and bank account are not stored in B4: they live in Redis with a TTL past the deadline and are rebuilt from the gateway when evicted. |

Resolved with the plan: payOS is called after the placing commit and the link saved in its own transaction (B6 5-1);
`PaymentStarted = {method, status, amount, qr_code, checkout_url, expires_at, account, link_error}` and `PaymentOut =
PaymentStarted + {paid_at, order_status, deadline_minutes}`; the status stream is opened with `fetch` and headers
(no token in the URL), sends the current state first, re-reads the database every 5 s and closes after a final
state; the expiry job runs in `core-worker run` with APScheduler every minute; an unknown `orderCode` is acked; the
`ORDER_CANCELLED` and `ORDER_STATUS_CHANGED` templates are reused for the timeout and the payment; the
`payments.txn_id` UNIQUE is the last guard against two concurrent deliveries; `order.payment_timeout_minutes` is read
at expiry time.

## Consequences

- B5 gains `link_error` and `account` in the payment shapes, two dev-only routes, and a different status for a
  failed link; B4 and B7 are unchanged.
- The owner's tasks before the live check: a payOS account, its three keys in `core_api/.env`, the webhook URL
  confirmed from a public address.
- C7 takes the refund list and `record_refund`.
