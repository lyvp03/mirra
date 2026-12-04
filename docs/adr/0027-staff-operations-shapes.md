# ADR 0027: staff operations, the shapes and rules the design leaves open (C7)

- Status: accepted by default (owner asked to continue with C7 on 2026-12-04; open to veto). Plan
  `docs/plans/c7-staff-operations.md` rev 1.
- Context: B1 `UC19`, `UC20`, `UC23`; B2 `UC23`; B4 `orders`, `payments`, `inventory-ledger`; B5 `3-3`, `3-4`, `6-2`,
  `7-1`; B6 `3-3`, `3-3-1`, `8`; B7 `4-4`, `4-6`; B8 screen list; ADRs 0015, 0025, 0026.

## Decisions

| ID | Decision |
| --- | --- |
| D1 | The phone check of a guest COD order (BR13) is not a column: the tick writes the note "Đã gọi xác nhận khách" into the `CONFIRMED` history row, and `phone_call_checked` in the staff shapes is derived from it. |
| D2 | A staff or admin transition the table does not allow answers `INVALID_TRANSITION` 409 (B6 3-3-1, the fake); `CANNOT_CANCEL` stays the buyer's code (B2 UC23 said otherwise). |
| D3 | `tracking_no` is optional at `POST /admin/orders/{id}/ship` (B1 UC20.3); the AI tool keeps asking for it (B7 4-6). |
| D4 | The refund list answers `RefundRow` (payment plus the order's code, buyer, status), not the S08 `PaymentOut` B6 named. |
| D5 | `GET /admin/orders` gains `payment_status` and `payment_method` filters (B1 UC20.1) beyond B5 3-3's `status, from, to, q`. |
| D6 | No index for `q` on phone and e-mail in C7; revisited with the load run of C11. |
| D7 | `POST /admin/payments/{id}/refund {refund_txn_ref, note?}`: the note is mailed and logged, not stored (no column in B4 `payments`); a payment not `REFUND_REQUIRED` answers `INVALID_TRANSITION`. |
| D8 | The "Cần hoàn tiền" list of B1 UC23 lives at `/admin/refunds` (Admin), B8 having no screen for it. |
| D9 | A stock adjustment publishes no event: B5 6-2 has none and availability is read live by the assistant. |
| D10 | The admin shell is built from the tokens and B8's component names (AdminSidebar, DataTable, StatCard), desktop only, without the chat launcher (staff chat stays on S24). |
| D11 | An adjustment's `note` is required for `ADJUST` and optional for `RECEIVE`. |
| D12 | Admin screens: 1024 px minimum, tables scroll sideways, no phone layouts (B8 "Staff/Admin chỉ desktop"). |

Resolved alongside: `AdminOrderDetail.actions` lists the transitions the caller may take, so neither the web nor the
tools copy the table; `history[].actor` is shown to staff only; `StockRow` and `LedgerRow` carry the fields of the
plan; date filters are inclusive Vietnam days; the `REFUNDED` template (name, code, amount, refund_txn_ref, link) with
the subject "Mirra đã hoàn tiền đơn hàng của bạn"; `SystemTransitions` becomes `TransitionRunner` for every actor;
`sales_report` and `GET /admin/reports/summary` belong to C9.

## Consequences

- B5 gains two filters, the `actions` and `actor` fields, the `RefundRow` shape and `/admin/refunds`; B4 is unchanged.
- The fake core of ai_service follows the same shapes in the same piece of work (core_api/CLAUDE.md).
- C9 takes the reports; staff invitations stay in C9 too.
