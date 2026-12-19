# ADR 0038: Units sold on the product card, and demo reviews

- Status: accepted (owner's request of 2026-12-19: show ratings and units sold on the products, and seed reviews for
  them).
- Context: B5 `ProductCard` and the product page carry `rating_avg` and `rating_count` but no sales figure (B5 sections
  3-2 and 3-3); a fresh shop has no delivered orders, so every product shows no rating and nothing sold.

## Decision

1. **`sold_count`.** `ProductCard` (list, `ids` lookups and product page) gains `sold_count`: the units on the lines of
   `DELIVERED` orders of the product's variants, 0 when there are none. Orders in any other status, including
   `RETURNED`, do not count.
2. **Computed on read.** Like the ratings (D15), the figure is a `SUM(quantity)` over the page of products being
   returned (`ReviewRepository.sold`); nothing is stored or kept in step.
3. **Deviation from B5.** The field is an addition to B5; it is not in the design documents, and `docs/design/` is not
   changed. `docs/api/core-api.openapi.json` is regenerated, and `ai_service` stays compatible: the fake core and its
   fixtures carry `sold_count`, the contract test does not compare it (as with `rating_count`), and the agent ignores it.
4. **`workers seed-demo`.** A command for development and the thesis demo only, never run by `seed` or in production:
   - adds 24 demo customers (`customerNN@demo.mirra.example`) with status `INVITED` and no password, so nobody can sign
     in as them;
   - adds, for every published product, 6 to 42 `DELIVERED` orders of one line each (code `88xxxxxxxx`, a paid COD
     payment, one status-history row), and a review on about half of the lines, weighted towards 4 and 5 stars;
   - is idempotent: the real order code is `yymmdd` plus 4 digits and never starts with `88`, so a second run finds
     those orders and adds nothing;
   - refuses to run when `ENV` is `prod`, which is also the value of an unset `ENV` (exit code 2, nothing written);
   - needs the products and the wards (`workers seed`) to be there first, and says so when they are not.

## Consequences

- Demo orders and customers are real rows: they show in the Admin lists, reports and revenue figures of a database
  where `seed-demo` was run. The command is not for a database that holds real orders.
- `sold_count` costs one extra grouped query per catalog response.
