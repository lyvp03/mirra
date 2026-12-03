# ADR 0024: a `get_cart` read tool for Customers, and lookup cards collapsed before a confirmation

- Status: accepted (owner, 2026-12-03).
- Context: B7 `4-2` (tool list by role: Customer has 8 tools, `add_to_cart` is the only one touching the cart),
  `4-3` (cards), `4-6`; B8 S06 (the cart page has a button "Hỏi Mirra về giỏ hàng"); ADR 0021 (cart answers).

## Context

In the C4 click test a signed-in customer with three lines in the cart asked "Giỏ của mình đang có gì?". The
assistant answered from the chat history (one item added through a confirmation card) and said it could not see
the whole cart. The Customer tool set has no tool that reads the cart: `AddToCartTool` reads it only to add up
quantities and does not return it to the model. Yet the cart page invites exactly this question.

The same test showed that a request such as "Thêm Poppy Skirt màu Đen size M vào giỏ" produces two product cards
(the search and the product detail the assistant looks up before writing) ahead of the confirmation card; on a phone
the customer scrolls past both before reaching Hủy / Xác nhận.

## Decision

1. **New read tool `get_cart`, Customer only.** No arguments; it calls `GET /cart` with the customer's access
   token (B7 4-3) and returns, as `content`, one line per item (name, colour, size, quantity, unit price, line
   total, stock warning), at most 8 lines, then the subtotal and the count; no card. Guest, Staff and Admin do not
   get it. The Customer count in B7 4-2 becomes 9. The prompt tells the model to answer cart questions with the tool
   and never from memory of earlier turns. Eval cases are added per the B7 coverage matrix.
2. **Products cards that precede a pending action in the same assistant turn render collapsed** on the web: one
   line with the number of products looked up and a button that expands them in place. Outfit cards and cards of
   other turns are untouched; the stored data and the SSE contract (B5 5-2) do not change, the web decides from
   the message's cards and its pending action, so a reload shows the same.

## Consequences

- `ai_service` has one more Customer tool and its tests; `docs/plans/read-tools.md` records it. The design's
  tool table is not edited (read-only); this ADR is the record.
- The S06 button keeps its wording.
- The collapsed state is a presentation rule only; a customer who wants the lookup can open it.
