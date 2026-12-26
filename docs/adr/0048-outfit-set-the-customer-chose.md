# ADR 0048: `suggest_outfit` can build the exact set the customer chose

- Status: **accepted** (owner, 2026-12-25: "ok làm đi, để phần ảnh thẻ đúng màu sau").
- Context: B7 4-4 (`suggest_outfit` arguments), B1 `UC31`, ADRs 0003 and 0045, plan `docs/plans/outfit.md`.

## Context

In a manual test the customer asked for a picnic outfit with a white top. The agent put a set together itself
from two product searches: Bella Top white with Sunny Shorts light blue. To "t muốn thử cả set" it then called
`suggest_outfit`, which answered three other sets; the shorts had become butter yellow.

- The tool takes one item (`slug`, `color`), so the agent could not ask for a given pair.
- The service offers one variant per partner product, the first in stock, so another colour is never a candidate.
- The reasons named other occasions (a walk, a cafe), and the reply recommended the second set, not the first.

## Decision

1. `suggest_outfit` gets two optional arguments, `partner_slug` and `partner_color` (departs from B7 4-4 by adding
   to it). With `partner_slug` the answer is that one set, or the reason it cannot be made; never another set in its
   place. Both items pass the checks of the first one, and `SetRule` (BR20). Without it nothing changes.
2. `role_customer.md`: an outfit request always goes through `suggest_outfit`; a set already described is kept item
   for item and colour for colour; Set 1 is the one to recommend.
3. `outfit.md`: with an occasion given, partners must suit it and no reason names another one. This replaces "do not
   repeat the occasion in all of them" of ADR 0045; reasons still differ, by the detail they talk about.

## Consequences

- No change to the database, the cards or the web.
- Not done, put off by the owner: a product card shows the product's first picture, whatever colour the reply
  names. Outfit cards are per variant and already show the right one.
