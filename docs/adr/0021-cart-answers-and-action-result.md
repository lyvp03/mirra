# ADR 0021: what the cart answers, the result of a confirmed action, and the signed-in chat in C4

- Status: accepted (owner, 2026-12-02)
- Affects: B5 `3-2` (cart, merge), B5 `5-2` (`action.result`), B7 `4-3` (cards), roadmap C4 and C10

## Context

The cart screens S05 and S06 warn "Chỉ còn n" and mark lines that can no longer be bought, and the merge after
sign-in may have to drop lines; B5 `3-2` names the routes but none of these members. A confirmed write of the
assistant (B5 `5-2`) reports its outcome only in text, so the web can tell a failure only by a Vietnamese prefix.
The chat opens to signed-in users in C4, while the tools of Staff and Admin reach the real core only in C7 and C9,
and a customer's chat already proposes outfits (UC31), which the roadmap puts in C10.

## Decision

1. A cart line also carries `available` (the stock when it is below the quantity, for the warning) and
   `purchasable` (the product is published and priced; a sold-out line stays, marked by `available`, as S06 shows);
   `POST /cart/merge` answers the lines it `skipped` and accepts an optional `Idempotency-Key`.
2. `action.result` gains `ok` (boolean).
3. The guest cart, kept in the browser, gets current prices from `GET /products/{slug}`; no public cart route.
4. In C4 the signed-in chat opens to Customers only; Staff and Admin get it in C7.
5. Outfit cards are shown from C4 with "Thêm cả set" (UC31 4a); "Thử cả set" comes with the try-on screens (C10).
6. The profile S15 leaves out height and weight (not in B4 `users`); the assistant asks for them when needed.

## Consequences

ai_service's fake core and the contract cases follow 1 and 2 in the same work. The openapi file of C11 lists them.
