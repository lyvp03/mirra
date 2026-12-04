# Plan: VietQR payment (roadmap C6, UC08, UC29, rev 1, 2026-12-03, approved)

Design: B1 `2-2`, `5-1`, `UC29`, `6-2`; B2 `UC08`, `UC29`; B3 `3-3` (`PaymentGateway → PayOSAdapter`, APScheduler in
`workers`), `4-5`; B4 `payments`, `7`; B5 `1-5`, `2-5`, `3-2` (`/orders/{code}/payment`, `/payment/stream`,
`/payments/payos/webhook`), `5-1`, `6-1`, `6-2` (`LATE_PAYMENT`), `6-3` (`mirra:payment:{order_code}`
`{status, order_status}`), `7-1` (`PAYMENT_GATEWAY_ERROR` 502, `INVALID_SIGNATURE` 400), `7-2`
(`order.payment_timeout_minutes` 15, public), `8-2`; B6 `2` (`Notifier`), `3-3` (`PaymentService.get/start/
handle_payos_webhook/reconcile/stream`, `PaymentGateway`, `PayOSGateway`, `OrderService.expire_unpaid`,
`OrderRepository.find_expired_unpaid`), `3-3-1`, `3-5` (`OrderExpiryJob`), `5-1` (payOS called after the commit),
`5-2`, `8`; B8 S08; B9 table D1–D4, test-code skeleton (`FakePaymentGateway`, fixture `fake_payos`). Needs C5
(`payments` complete, `AWAITING_PAYMENT` rows, `PaymentGateway` interface, `Notifier`). payOS facts marked
**[payOS: verify]** were read from payos.vn/docs on 2026-12-03 and must be re-checked against docs.payos.vn before
the live run (roadmap D2).

Owner decisions (2026-12-03): D1–D13 of section 9 approved as proposed, recorded in ADR 0026.

## 1. core_api

| Layer | Content |
| --- | --- |
| Database | No migration: B4 4.14 is complete (ADR 0025); `ix_orders_status_created_at` of B4 8-1 serves `find_expired_unpaid`; `payments.txn_id` UNIQUE exists |
| domain (`domain/payments.py`, new, pure) | `PaymentDeadline.expires_at(created_at, minutes)`; `payos_signature(data, checksum_key)` and `payos_request_signature(amount, cancel_url, description, order_code, return_url, key)` (HMAC-SHA256 hex over `key=value&…` with keys sorted, `None` → `""`, bool → `true/false`, lists → compact JSON **[payOS: verify]**); `verify_signature` in constant time; `PaymentOutcome` enum of `handle_payos_webhook` (`PAID`, `DUPLICATE`, `LATE_PAID_REOPENED`, `LATE_PAID_REFUND`, `IGNORED_UNKNOWN_CODE`); history notes `NOTE_PAYMENT_TIMEOUT = "Quá hạn thanh toán"`, `NOTE_LATE_PAYMENT = "Thanh toán đến muộn, mở lại đơn"`, `NOTE_LATE_PAYMENT_FOUND = "Đã nhận thanh toán khi đối soát"` (B2 UC29; Vietnamese because S18 shows `note`, D12) |
| adapters (`adapters/payments.py`) | Keep `PaymentGateway`; `PaymentLink` gains `account: BankAccount \| None` (`bin`, `account_number`, `account_name`: S08 "thông tin tài khoản"); `PaymentNotice` gains `link_id`, `paid_at`. `PayOSGateway(httpx.AsyncClient, client_id, api_key, checksum_key, base_url, return_url, cancel_url, timeout=10s)`: `create_link` → `POST /v2/payment-requests` with headers `x-client-id`, `x-api-key`, body `{orderCode:int, amount, description, returnUrl, cancelUrl, expiredAt: unix seconds, signature}` **[payOS: verify]**, answer `data.{paymentLinkId, checkoutUrl, qrCode, bin, accountNumber, accountName}`; non-"00" code or transport error → `AppError("PAYMENT_GATEWAY_ERROR")`; `parse_webhook(body)` → JSON `{code, desc, success, data, signature}`, verifies `signature` over `data` **[payOS: verify]** else `INVALID_SIGNATURE`, maps `data.orderCode → code`, `data.reference → txn_id`, `data.amount`, `paid = success and data.code == "00"`, `data.transactionDateTime → paid_at`; `get_status(code)` → `GET /v2/payment-requests/{code}` (`status PAID/PENDING/CANCELLED/EXPIRED`, `transactions[0].reference`) **[payOS: verify]**, `None` on transport error (B6 3-5: unreachable ≠ unpaid); `cancel_link(code)` → `POST /v2/payment-requests/{code}/cancel`. `FakePaymentGateway(redis, checksum_key="fake")`: deterministic `qr_code`, `checkout_url = "{web_url}/dev/payos/{code}"`, `account = (970422, "FAKE000{code}", "MIRRA FAKE")`, `link_id = f"fake-{code}"`; `pay(code, amount, reference)` records the payment in Redis `core:fakepayos:{code}`; `parse_webhook` uses the same signature scheme with the fake key; `get_status` reads Redis; `unreachable` flag for tests. `PaymentLinkCache(redis)`: the `PaymentLink` JSON under `core:payment:link:{code}`, TTL `payment_timeout_minutes + 60 min` (B4 has no QR column; rule 3, D13) |
| repositories | `OrderRepository.find_expired_unpaid(before, limit=100)`: `method = VIETQR AND payments.status = UNPAID AND orders.status = AWAITING_PAYMENT AND orders.created_at < before`, oldest first, ids only (each order is re-read `FOR UPDATE` in its own transaction); `PaymentRepository.get_by_order(order_id, for_update)` |
| services | `PaymentService(gateway, link_cache, notifier, emails, settings, uow_factory, clock)`: `start` (VIETQR: `Payment UNPAID`, no gateway call inside the transaction, B6 5-1), `attach_link(order)` (after the commit: `create_link`, save `gateway_ref` in its own transaction, cache; failure logged, returns `None`), `get(code, access) -> PaymentOut` (re-creates a missing link while `AWAITING_PAYMENT`; `PAYMENT_GATEWAY_ERROR` when that fails too), `handle_payos_webhook(body) -> PaymentOutcome`, `reconcile(uow, order) -> bool \| None` (`None` = unreachable), `stream(code, access)`; `mark_paid(uow, order, notice)` shared by webhook and reconcile. `OrderService`: `expire_unpaid(now) -> int`, `cancel_by_buyer` adds `cancel_link` + `notify` after commit for VIETQR, `place` calls `attach_link` after the commit and before the idempotent answer is replaced; `transition_system(uow, order, to, note)` used by webhook, reconcile and expiry so every `SYSTEM` row runs the same effects (`MARK_PAID`, `NOTIFY_PAYMENT`, `GIVE_BACK_STOCK`, `RETAKE_STOCK_OR_REFUND`) |
| api | `api/payments.py`: `GET /orders/{code}/payment`, `GET /orders/{code}/payment/stream`, `POST /payments/payos/webhook` (`core_api/api/sse.py` after `ai_service/api/sse.py`: prime, ping every 15 s, `X-Accel-Buffering: no`); `api/dev.py` mounted only when `ENV=dev` and `PAYMENT_GATEWAY=fake`: `POST /dev/payos/pay {code, amount?, reference?}` (signs a fake webhook body and runs it through `handle_payos_webhook`), `POST /dev/orders/expire {now?}` |
| worker | `workers/order_expiry.py` `OrderExpiryJob(order_service).run()`; `workers/app.py run` starts the e-mail consumer and an APScheduler `AsyncIOScheduler` `IntervalTrigger(minutes=1)` (B3 3-3, B6 3-5; ai_service does the same for `WebcamSweepJob`); env `ORDER_EXPIRY_ENABLED` (default true, rule 9); templates `late_payment.html` (two variants by `reopened`), `ORDER_STATUS_CHANGED` reused for "Đã thanh toán", `ORDER_CANCELLED` reused for the timeout (`reason = NOTE_PAYMENT_TIMEOUT`); `SUBJECTS[LATE_PAYMENT]` |
| config | `payment_gateway: Literal["fake","payos"] = "fake"`, `payos_client_id`, `payos_api_key: SecretStr`, `payos_checksum_key: SecretStr`, `payos_base_url = "https://api-merchant.payos.vn"`; one-off `core-worker confirm-webhook` command → `POST /confirm-webhook {webhookUrl}` **[payOS: verify]**; `prod` + `payos` without keys → `RuntimeError` at start; `prod` + `fake` → warning only (D1). Return and cancel URLs: `{public_web_url}/checkout/payment/{code}?from=payos` (D5) |

## 2. Endpoints (`/api/v1`; shapes this plan fixes, one ADR 0026)

| Route | Body and answer |
| --- | --- |
| `POST /orders` with `payment_method = VIETQR` | Same body; 201 `PlacedOrder` whose `payment` becomes `PaymentStarted = {method, status, amount, qr_code \| null, checkout_url \| null, expires_at \| null, account: {bin, account_number, account_name} \| null, link_error: "PAYMENT_GATEWAY_ERROR" \| null}`; `order.status = AWAITING_PAYMENT`. COD answers the nulls. When payOS fails the order is still created and the answer is 201 with `link_error` (rule 2, D3), not the 502 of B5 |
| `GET /orders/{code}/payment` (Owner; `X-Order-Token` for guests) | `PaymentOut = PaymentStarted + {paid_at, order_status, deadline_minutes}`; a missing link is re-created here (B6 5-1); `PAYMENT_GATEWAY_ERROR` 502 only if that fails; for COD or a non-`AWAITING_PAYMENT` order the link fields are null; access errors as `GET /orders/{code}` |
| `GET /orders/{code}/payment/stream` (Owner) | SSE `event: payment.status`, `data: {status, order_status, paid_at, expires_at}`; the current state at once, then on every `mirra:payment:{code}` message and on every 5 s tick (re-read from the DB: a lost message never sticks, B5 6-3); closes after `PAID`, `CANCELLED`, or `expires_at + 60 s`; `: ping` every 15 s; the web opens it with `fetch` + `Authorization` / `X-Order-Token` headers as the chat does (`readSse`), no token in the query string |
| `POST /payments/payos/webhook` (payOS) | Raw body ≤ 64 KB; `INVALID_SIGNATURE` 400; valid: 200 `{"success": true}` for `PAID`, `DUPLICATE`, both late branches and an unknown `orderCode` (payOS's confirm-webhook test call **[payOS: verify]**, rule 6); amount ≠ `payments.amount` → 400 `VALIDATION_ERROR` (`errors[].field = data.amount`), nothing written, logged at error (D7); `success = false` notices are acked and ignored. Under the general per-IP limiter only (D8) |
| `POST /dev/payos/pay`, `POST /dev/orders/expire` | dev only (section 1) |

## 3. Behaviour the design leaves open

1. `place` with VIETQR: the transaction is C5's with status `AWAITING_PAYMENT` (row `(None, AWAITING_PAYMENT)`),
   payment `UNPAID`, then commit, then `attach_link` (B6 5-1: no row locks while waiting on the network), then the
   idempotent answer is `replace`d with the link included. A retry that finds the placeholder rebuilds the answer
   with the cached link (or re-creates it).
2. `attach_link` failure: logged, `gateway_ref` stays null, answer 201 with `link_error`; S08 calls `GET …/payment`,
   which retries once per request; payOS refuses a second link for the same `orderCode` **[payOS: verify]**, so a
   half-created link is found by `get_status` and its `paymentLinkId` saved instead of a new one.
3. The QR string and account are not in B4; they live in Redis (`PaymentLinkCache`) with a TTL past the deadline and
   are rebuilt from the gateway when evicted (`get_status` has no `qrCode` **[payOS: verify]** → `checkout_url =
   https://pay.payos.vn/web/{gateway_ref}` **[payOS: verify]** and `qr_code: null`; S08 then shows the payOS button
   instead of the QR). No column added.
4. `expires_at = order.created_at + order.payment_timeout_minutes` (B5 7-2; `payments` has no `created_at`, B4 7);
   payOS `expiredAt` gets the same instant. Changing the setting changes the deadline of open orders too.
5. Webhook (B6 5-2, B5 5-1): `parse_webhook` → one unit of work: `get_by_txn(reference)` found → `DUPLICATE` (B9
   D2); `get_by_code(orderCode, for_update)` none → `IGNORED_UNKNOWN_CODE`; payment amount ≠ notice amount → reject
   (rule 6); order `AWAITING_PAYMENT` → `mark_paid` (`PAID`, `txn_id`, `paid_at`) + `transition_system(
   AWAITING_CONFIRMATION)` → `after_commit`: `notify("mirra:payment:{code}", {status: "PAID", order_status})`,
   e-mail `ORDER_STATUS_CHANGED` ("Đã thanh toán, chờ xác nhận"); order `CANCELLED` and payment `UNPAID` → late branch
   (rule 7); anything else already paid → `DUPLICATE` semantics (acked). The `txn_id` UNIQUE is the last guard
   against two concurrent deliveries; the `IntegrityError` is caught and answered as `DUPLICATE`.
6. Amount mismatch and unknown code are not errors of ours: unknown code is acked (payOS's URL check), mismatch is
   refused 400 and logged; neither touches the DB (B5 2-5). The buyer is not told; the owner sees the log.
7. Late payment (B6 3-3-1 last row, 5-2; B2 UC08): `mark_paid`, then `lock_many` the variants and `StockPolicy.take`
   (reason `ORDER_PLACED`, note `NOTE_LATE_PAYMENT`, all-or-nothing); success → `transition_system(CANCELLED →
   AWAITING_CONFIRMATION)`, history note `NOTE_LATE_PAYMENT`, e-mail `LATE_PAYMENT` (`reopened: true`);
   `InsufficientStock` → payment `REFUND_REQUIRED`, order stays `CANCELLED`, no history row, e-mail `LATE_PAYMENT`
   (`reopened: false`, "shop sẽ hoàn tiền"); staff see it in C7's refund list. Both branches `notify` the channel.
   A paid-late order is accepted automatically when stock allows (D9).
8. `expire_unpaid(now)` (UC29, B6 3-5): `find_expired_unpaid(now − timeout)`; per order its own unit of work: re-read
   `FOR UPDATE`, re-check status and age (a webhook may have won); `reconcile`: `get_status` `None` → skip, counted,
   retried next minute; paid → `mark_paid` + `transition_system(AWAITING_CONFIRMATION, note=NOTE_LATE_PAYMENT_FOUND)`
   + e-mail `ORDER_STATUS_CHANGED`; unpaid → `cancel_link` (failure logged, still cancels: a later webhook goes
   through rule 7), `transition_system(CANCELLED, note=NOTE_PAYMENT_TIMEOUT)` with `GIVE_BACK_STOCK`, e-mail
   `ORDER_CANCELLED` (`reason = NOTE_PAYMENT_TIMEOUT`), `notify`. Returns the number handled. One exception never
   stops the loop (B6 3-5).
9. The job runs in `core-worker run` every minute (APScheduler, `max_instances=1`, `coalesce=True`).
   `ORDER_EXPIRY_ENABLED=false` for `scripts/contract_core.py` and the contract run: fixture order 2611030001 is a
   VietQR order in `AWAITING_PAYMENT` dated 2026-11-28 and would be cancelled on the first tick (D10).
10. Buyer cancel during `AWAITING_PAYMENT` (C5 rule 8 unchanged) adds, for VIETQR, `after_commit`: `cancel_link`
    (best effort) and `notify({status: "UNPAID", order_status: "CANCELLED"})` so S08 closes (B5 6-3).
11. Closing S08 changes nothing server-side: the order waits for the webhook or the job. S09, S10, S17 and S18 show
    "Chờ thanh toán" with a "Thanh toán" link back to S08 while `AWAITING_PAYMENT` and `VIETQR`; the `ORDER_PLACED`
    mail for VietQR carries the payment link and the deadline.
12. Streams: one subscriber per open S08; `Notifier.subscribe` ticks already (core/jobs.py); the handler stops when
    the client disconnects or at `expires_at + 60 s`. `stream` is `PaymentService.stream(code, access)` (B6).
13. Settings: only `order.payment_timeout_minutes` (B5 7-2, exists, public → the web shows "15 phút"). payOS
    credentials are deployment secrets (B3 5-4), not Admin settings.
14. Left for C7: `list_refund_required`, `record_refund` (UC23.2, `refund_txn_ref`, `refunded_at`, template
    `REFUNDED`); admin order detail shows `gateway_ref`, `txn_id`, `paid_at`. No ai_service event (C5 rule 11).

## 4. Payment state and reconciliation

| Situation | Who | Payment | Order | Side effects | Mail / notify |
| --- | --- | --- | --- | --- | --- |
| place VIETQR | BUYER | UNPAID, link after commit | AWAITING_PAYMENT | TAKE_STOCK, CREATE_PAYMENT | ORDER_PLACED (+ payment link) |
| webhook PAID, amount ok, AWAITING_PAYMENT | SYSTEM | PAID, txn_id, paid_at | AWAITING_CONFIRMATION | MARK_PAID, NOTIFY_PAYMENT | ORDER_STATUS_CHANGED; `PAID` |
| webhook, txn_id seen | — | — | — | — | 200 ack |
| webhook, unknown code | — | — | — | log | 200 ack |
| webhook, amount mismatch | — | — | — | log error | 400 VALIDATION_ERROR |
| webhook bad signature | — | — | — | log | 400 INVALID_SIGNATURE |
| buyer cancel in AWAITING_PAYMENT | BUYER | UNPAID | CANCELLED | GIVE_BACK_STOCK, cancel_link | ORDER_CANCELLED; `CANCELLED` |
| job: > timeout, payOS unreachable | SYSTEM | — | unchanged | retry next tick | — |
| job: > timeout, payOS says PAID | SYSTEM | PAID | AWAITING_CONFIRMATION | MARK_PAID (note LATE_PAYMENT_FOUND) | ORDER_STATUS_CHANGED; `PAID` |
| job: > timeout, unpaid | SYSTEM | UNPAID | CANCELLED | cancel_link, GIVE_BACK_STOCK (note PAYMENT_TIMEOUT) | ORDER_CANCELLED; `CANCELLED` |
| webhook PAID after CANCELLED, stock back | SYSTEM | PAID | AWAITING_CONFIRMATION | RETAKE_STOCK_OR_REFUND → take (note LATE_PAYMENT) | LATE_PAYMENT (reopened); `PAID` |
| webhook PAID after CANCELLED, no stock | SYSTEM | REFUND_REQUIRED | CANCELLED | RETAKE_STOCK_OR_REFUND → refund | LATE_PAYMENT (refund); `REFUND_REQUIRED` |

Every row that touches an order locks its row first; webhook, job and buyer cancel on the same code serialise
(PAY-08).

## 5. web

| Screen | Content |
| --- | --- |
| S07 `checkout-screen.tsx` | VietQR radio enabled; `payment_method` state; hint "Quét QR ngân hàng, thanh toán trong {minutes} phút" (`order.payment_timeout_minutes` from `/settings/public`); on 201 with `VIETQR` → `rememberPlaced`, `router.push('/checkout/payment/{code}')`; COD unchanged |
| S08 `(shop)/checkout/payment/[code]` (`components/payment/payment-screen.tsx`) | `usePayment(code, token)` → `GET /orders/{code}/payment`; QR drawn from `qr_code` with `qrcode` (new dependency, SVG, D6); amount, "Nội dung: {code}", account, "Mở trang payOS" (`checkout_url`); countdown from `expires_at`; `usePaymentStream` (fetch + `readSse`, reconnect with backoff); `PAID` → `router.replace('/checkout/success/{code}')`; `CANCELLED` → banner + links; expired → banner "Hết hạn thanh toán, đơn sẽ tự hủy" + refetch; `link_error`/`qr_code: null` → "Thử lại" and the payOS button; "Hủy đơn" reuses `cancel-order.tsx`; "Đổi sang COD" of B8 not offered (D4); `?from=payos` shows "Đang kiểm tra thanh toán…" until the stream answers; 390 px; guests send `X-Order-Token` from `sessionStorage` |
| S09 `order-placed.tsx` | VietQR: "Đã thanh toán {amount} qua VietQR" when `PAID`; `AWAITING_PAYMENT` → "Chưa thanh toán" + button to S08 |
| S17, S18/S10 | payment badge labels for `UNPAID`/`PAID`/`REFUND_REQUIRED`/`REFUNDED`; "Thanh toán ngay" → S08 while `AWAITING_PAYMENT` + `VIETQR`; `paid_at` shown |
| `lib/orders/schemas.ts`, `api.ts` | `paymentStartedSchema` with the nullable fields, `paymentOutSchema`, `getPayment`, `openPaymentStream` |

## 6. ai_service

No shape it reads changes (`OrderDetail.payment` keeps `{method, status, amount, paid_at}`). `scripts/contract_core.py`
and the contract run document `ORDER_EXPIRY_ENABLED=false` (rule 9). Fixture status chains already start at
`AWAITING_PAYMENT` for VietQR orders.

## 7. Contract cases (fake and real)

| ID | Case |
| --- | --- |
| CON-16 | `GET /orders/2611030001` on both: `AWAITING_PAYMENT`, `VIETQR`, `UNPAID`, `paid_at null`; 2611030003 `PAID` with `paid_at` (fixtures unchanged: the worker job left them alone) |

## 8. Tests and commits

| ID | Checks |
| --- | --- |
| PAY-01 | `domain/payments.py`: request and webhook signatures against vectors computed with the payOS sample rules; constant-time compare; `expires_at`; a tampered field fails |
| PAY-02 | `PayOSGateway` on `httpx.MockTransport`: headers and body, `expiredAt` seconds, `"00"` ok, other codes and transport errors → `PAYMENT_GATEWAY_ERROR` / `None` for `get_status`; `parse_webhook` happy, `INVALID_SIGNATURE`, `success=false` |
| PAY-03 | `FakePaymentGateway`: deterministic link, `pay` then `get_status`, `unreachable`, its webhook body passes its own `parse_webhook` |
| PAY-04 | place VIETQR (API, DB): `AWAITING_PAYMENT`, stock taken, payment `UNPAID`, link in the answer and cached, `gateway_ref` saved, mail with payment link; gateway failure → 201 with `link_error`, `GET …/payment` re-creates; idempotent retry answers the link; roles and guest token as C5 |
| PAY-05 | webhook (API, DB): B9 D2 twice; unknown code 200; bad signature 400 nothing written; amount mismatch 400 nothing written; `AWAITING_CONFIRMATION` + history row + `ORDER_STATUS_CHANGED` job + notify message |
| PAY-06 | late payment both branches (B9 D4) |
| PAY-07 | `expire_unpaid` with a frozen clock (B9 D3): younger orders untouched; unreachable gateway skipped and counted; paid at payOS → confirmed with note; unpaid → `cancel_link`, `CANCELLED`, stock and ledger back, mail, notify; one failing order does not stop the others; COD never selected |
| PAY-08 | **concurrency**: webhook vs buyer cancel vs job on one order (`asyncio.gather`) → one outcome per pair, stock consistent, never two `PAID` writes; two identical webhooks at once → one `PAID`, one `DUPLICATE` |
| PAY-09 | SSE: first frame is the current state; a `notify` arrives within one tick; closes on `PAID`, `CANCELLED`, deadline; `: ping`; access errors before the stream |
| PAY-10 | worker: scheduler registers the job, `ORDER_EXPIRY_ENABLED=false` skips it; templates render |
| WPAY-01..04 | web: S07 VietQR path → S08; S08 with mocked `GET …/payment` and stream (PAID → S09, CANCELLED, expired, `link_error` retry, cancel dialog); S18/S10 "Thanh toán ngay"; 390 px |
| E2E | `scripts/e2e_payments.py` (fake gateway): guest VietQR order → S08 data → `POST /dev/payos/pay` → stream says PAID → detail `AWAITING_CONFIRMATION` → mail; second order → `POST /dev/orders/expire {now: +16 min}` → `CANCELLED`, stock back, mail → late pay → reopened; third order with the last unit bought meanwhile → `REFUND_REQUIRED`; duplicate webhook; Playwright flow for S08 on the fake |

Commits, each green: plan and ADR 0026 → `feat(core_api): payOS signatures, PayOSGateway and the fake gateway` →
`feat(core_api): VietQR order placement with the payment link, GET /orders/{code}/payment` → `feat(core_api):
signed idempotent payOS webhook with late payment` → `feat(core_api): payment status over SSE` → `feat(core_api):
expire unpaid VietQR orders every minute with reconciliation (core-worker)` → `feat(core_api): dev endpoints to pay
and expire with the fake gateway` → `docs(ai_service): contract run without the expiry job, CON-16` → `feat(web):
VietQR at checkout and the payment screen (S08)` → `feat(web): payment state on S09, S17, S18, S10` → E2E and
progress.

## 9. Conflicts, gaps and decisions

Owner decides (most urgent first):

| ID | Question | Proposal |
| --- | --- | --- |
| D1 | No payOS account yet (roadmap D2) | `PAYMENT_GATEWAY=fake\|payos` (default `fake`); everything runs and is demonstrable on the fake; the live check (`scripts/e2e_payments.py --live`, a 1,000 ₫ order) when the account exists; prod with `fake` only warns |
| D2 | payOS facts the design abstracts (signature strings, `expiredAt` unit, description limit 25 chars / 9 for an unlinked bank account, duplicate `orderCode` refusal, confirm-webhook test call, `pay.payos.vn/web/{id}`) | Marked **[payOS: verify]**; checked against docs.payos.vn and the sandbox on the first live run; findings appended to ADR 0026 |
| D3 | B5 5-1 says `PAYMENT_GATEWAY_ERROR` 502 when the link cannot be created although "đơn vẫn tạo"; a 502 would lose the guest's `order_token` | 201 with `payment.link_error` and null link fields; the 502 is answered by `GET /orders/{code}/payment` when the retry fails too |
| D4 | B8 S08 offers "Đổi sang COD"; no route in B5, no row in B6 3-3-1 | Not offered in C6 (buyer cancels and orders again as COD); ADR if wanted later |
| D5 | payOS `returnUrl` / `cancelUrl` | Both `{web}/checkout/payment/{code}?from=payos`; S08 waits for the stream rather than trusting the redirect |
| D6 | QR rendering in the browser | `qrcode` npm package (SVG, MIT); alternative is payOS's `checkout_url` only |
| D7 | Amount mismatch answer | 400 `VALIDATION_ERROR`, nothing written, error log; no new code |
| D8 | Rate limit on the webhook route | General per-IP limiter only; the signature is the authentication (B5 2-5) |
| D9 | Paid-late order reopened automatically | Yes, as B6 3-3-1 last row; all-or-nothing on stock; buyer informed by `LATE_PAYMENT` mail in both branches |
| D10 | The expiry job would cancel the contract fixture order 2611030001 | `ORDER_EXPIRY_ENABLED` env (default true); the contract and e2e scripts start the worker with it off |
| D11 | Description sent to payOS = our 10-digit code (B5 8-2) vs the 9-character limit for an unlinked bank account | Keep the code; found at D2's live check; fallback the last 9 digits recorded in the ADR |
| D12 | History notes for system transitions (B2 UC29 `PAYMENT_TIMEOUT`, `LATE_PAYMENT_FOUND`) | Vietnamese constants (section 1) since S18 displays `note` |
| D13 | Where the QR string lives (B4 has no column) | Redis cache with TTL, rebuilt from payOS when evicted; no schema change |

Resolved by this plan (in the ADR): payOS called after the commit and the link saved in its own transaction (B6
5-1); `PaymentStarted`/`PaymentOut` fields; stream opened with headers over `fetch` instead of `EventSource`; the
job in `core-worker run` with APScheduler as ai_service does; unknown `orderCode` acked; `ORDER_CANCELLED` and
`ORDER_STATUS_CHANGED` reused for timeout and payment (B5 6-2 has no `EXPIRED`/`PAID` template); `txn_id` UNIQUE
as the last guard for concurrent deliveries; `order.payment_timeout_minutes` read at expiry time.

## 10. Progress

2026-12-04: built, tested and pushed (branch `feat/core-api-foundation`).

- core_api (`e1c4638`, `482e700`): payOS signatures and gateway, the fake gateway, VietQR placement with the link
  after the commit, `GET /orders/{code}/payment`, the signed idempotent webhook with both late-payment branches,
  the status stream over SSE, the expiry job every minute in core-worker, dev routes to pay and to expire. 1403
  tests; contract run on the real core: 107 real cases (CON-16 included).
- web (`678cdea`, `d742ce9`, `08f32ff`): VietQR at checkout, S08 with the QR, countdown, stream and cancel, payment
  state on S09/S17/S18/S10. 555 unit and 170 browser tests.
- Click tests on the fake gateway (two agents, accounts `uitest9*@example.com`, orders 2612040042–48): pay in time
  (S08 → S09 in ~100 ms after the webhook), duplicate webhook, expiry with the note and the mail, late payment
  reopening the order, late payment with the stock gone → REFUND_REQUIRED, cancel from S08, Customer "Thanh toán
  ngay" from S17/S18, 390 px flow, bad signature → 400. All steps passed except the late-payment e-mail, which
  the worker dropped because the template wanted `amount` and the service did not pass it: fixed, and the order
  tests now render every queued mail.
- Left open: the live payOS check (account, keys, webhook confirmation: owner), the `[payOS: verify]` facts, a
  mail-queue dead letter is still silent for the buyer (worker log only).
- Observed, small, fixed in the follow-up commit: the address block of S07 flashed the new-address form before the
  address book loaded; S08 of a cancelled-but-paid order said nothing about the refund; the copy button was 36 px
  on phones.
