# ADR 0043: staff answers come with a table, not a list of codes

- Status: **accepted** (owner, 2026-12-22, about an answer that listed ten order codes and said one
  more "không hiển thị": "trả lời như này thì có ích gì").
- Context: B7 4-2 (tools by role), 4-3 (cards); B5 SSE events of `POST /chat/sessions/{id}/messages`;
  ADR 0042.

## Context

`list_orders` and `low_stock` returned text only. The model copied the codes into its answer, a bare
list nobody can act on: no customer, no time, no total, no link, and the tool stopped at 10 rows, so
the answer said one order "is not shown" without a way to see it. B7 4-3 gives cards to the shop's
tools (products, cart, try-on) but none to the staff ones.

## Decision

1. Two new cards, emitted as SSE events like the others and saved with the message:
   - `orders` (`card.orders`): code, status, placed at, total, item count, receiver name and phone,
     payment method and status, guest or not, and `needs_call` (awaiting confirmation, not phoned yet,
     a guest paying COD); plus `total`, and the `status` and `q` the tool was asked with.
   - `stock` (`card.stock`): product, colour, size, SKU and units left; plus `total`.
2. The web shows them as tables under the answer. A code links to the order (A02), a product to its
   page (A06), and a footer says "Đang hiện n/total" with "Xem tất cả" opening A01 or A05 with the same
   filters.
3. `list_orders` takes up to 20 rows (10 by default). Its text, and `low_stock`'s, ends with a note
   that the user already sees the rows in a table. The Staff and Admin prompts say: do not list the
   rows or codes again; answer in one to three sentences (how many, what stands out, one next step);
   when the total is larger than the rows, say how many are shown.

## Consequences

- Answers are short, and every row is one click from its page. The list stays exact because it comes
  from the tool, not from the model's copy.
- Two more card types in B7 4-3 and two more events in B5; old messages without them are unchanged.
- `sales_report` still answers in text; it gets a card only if the owner asks.
