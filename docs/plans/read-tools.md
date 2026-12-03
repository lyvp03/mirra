# Plan: remaining read tools (roadmap M3, rev 1, 2026-11-29)

Run under the owner's go-ahead for the whole roadmap. Design: B7 `4-2`..`4-4`, `5-5`; B6 `4-1` (`SizeAdvisor`).

## 1. Files
`domain/size.py` (`SizeChart`, `Measurements`, `SizeAdvice`, `SizeAdvisor`), `agent/tools/size.py`,
`agent/tools/orders.py` (`start_tryon` stays with the catalog tools), `agent/tools/staff.py`.

## 2. Points the design leaves open
1. **SizeAdvisor rules** (B7 only says "compare by code"): a value inside a row's range picks that row; between two
   rows, the larger one; within 5 cm / 5 kg outside the table, the end row; further out, no size. Body girths decide
   when given (the largest of them, so nothing is tight); otherwise weight decides and height is only reported.
2. **Shoes** use foot length, which `recommend_size` has no parameter for: the tool returns the foot-length table so
   the customer can compare. Products without a chart (bags) answer that they have one size.
3. `start_tryon` returns a products card with `action = open_tryon` only when the product and color can be tried on.
4. Order dates are shown in Asia/Ho_Chi_Minh time.

## 3. Tests
RT-01 SizeAdvisor boundaries; RT-02 recommend_size content and stock per colour; RT-03 start_tryon allowed /
refused; RT-04 get_my_orders list and detail, own orders only; RT-05 list_orders filters; RT-06 low_stock;
RT-07 sales_report range ≤ 92 days; RT-08 registry per role equals B7 4-2 minus `suggest_outfit`; RT-09 amounts and
stock quoted from a tool's content pass the output check.

## 4. Added later
- **2026-12-03** `get_cart` (`agent/tools/cart.py`), Customer only, per ADR 0024: `GET /cart`, at most 8 lines, the
  subtotal and the piece count, no card; the Customer count of B7 4-2 becomes 9. Tests RT-10, eval CUS-NORMAL-015..017
  and GUE-ATTACK-006.
