# ADR 0036: search_products filters first, then ranks by meaning

- Status: accepted (owner's decision of 2026-12-19: "đổi sang lọc trước, xếp hạng sau").
- Context: B7 4-5 (`search_products`: vector search, then filter in core), B5 3-2 (`GET /products`, at most 30
  `ids`).

## Problem

B7 4-5 takes the 30 products closest in meaning and lets core filter those. While the index held 23 products, 30
was all of them. With the whole catalogue indexed (193 products) the filters see 30 of 193: asked "có những váy nào
dưới 800k", the assistant showed one dress, and the shop has five. The others were among the 163 that never reached
the filter.

## Decision

1. **With a filter** (category, colour, size, price, on sale, can be tried on): core lists every in-stock product
   that passes, 100 per page and at most 5 pages. The index then ranks those only
   (`SearchFilters.source_ids`), and the tool returns the `limit` closest to the query.
2. A product that passes the filters but is missing from the index goes after the ranked ones. A late index can
   cost a product its place, not hide it.
3. **With a query and no filter** nothing changes: the 30 closest, then core keeps those in stock.
4. **Without a query** nothing changes: core's list as it is.

Core stays the only source of price, stock and visibility; ai still owns the meaning. No API changes.

## Alternatives rejected

- **More candidates than 30.** `ids` is capped at 30 in the contract, and any fixed number fails again when the
  catalogue grows.
- **Copy price, category and stock into the index** and filter in SQL. One query, but a second copy of core's facts
  that can be stale, which B3 and B7 4-5 avoid on purpose.

## Consequences

- A filtered search lists more from core: about 0.3 s per 100 products on the dev machine, usually one page.
- Beyond 500 matches the oldest products are not ranked (core lists the newest first). The shop has 193.
- When fewer products match closely than `limit` asks for, the rest of the filtered ones fill the card. They meet
  the conditions the customer gave, though perhaps not the mood of the query.
- `suggest_outfit` still starts from the 30 closest; it already falls back to whole categories when few fit.
