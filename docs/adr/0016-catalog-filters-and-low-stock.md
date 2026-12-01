# ADR 0016: two catalog filters, several categories at once, and "only n left"

- Status: accepted (owner, 2026-12-01)
- Affects: B5 `3-2` (`GET /products`, `GET /products/{slug}`), B8 S01–S04

## Context

The screens of B8 show things the catalog API of B5 `3-2` cannot answer:

- "Sale" in the header and "Đang giảm giá" on the list (S01, S02);
- "Có thử đồ AI" as a list filter (S02);
- an "Áo" menu entry that covers three categories (shirts, tees, knitwear), while `category` names one;
- "only n left" next to the sizes when stock is at or below the low-stock threshold (S04), while the API says
  only `in_stock`.

## Decision

1. `GET /products` also takes `on_sale=true` (a promotion is active now) and `try_on=true` (`try_on_enabled`).
2. `category` takes one slug or several separated by commas; a product of any of them matches.
3. The variants of `GET /products/{slug}` carry `low_stock`: the stock when it is between 1 and
   `inventory.low_stock_threshold`, otherwise `null`. Lists do not carry it.

## Alternatives rejected

- Leaving those parts of the screens out: the design shows them, and each is a small query.
- Filtering in the browser: wrong totals and pages.
- A parent category in the database: a column and a second level for one menu entry (B4 has a flat list).
- Returning the stock of every variant: B5 deliberately shows only whether a variant can be bought; the low-stock
  line needs the number only when it is small.

## Consequences

All additions are optional, so callers written against B5 keep working, `ai_service` included. Its fake core
supports the same parameters, so a later use there is tested against the same behaviour. The openapi file to be
written in C11 must list them.
