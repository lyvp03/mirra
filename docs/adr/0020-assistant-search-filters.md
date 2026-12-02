# ADR 0020: the assistant's product search can ask for promotions and try-on

- Status: accepted (owner, 2026-12-02)
- Affects: B7 `4-4` (`search_products` arguments), B7 `5-5`

## Context

ADR 0016 added `on_sale` and `try_on` to core's `GET /products`, after B7 had fixed the arguments of
`search_products` (query, category, colour, size, price range, limit). Asked for "chân váy đang giảm giá dưới 800
nghìn", the assistant could only guess from the words: it named 3 of the 7 matching skirts and its product cards
mixed in skirts without a promotion.

## Decision

`search_products` takes two more optional arguments, `on_sale` and `try_on`, passed to core as they are. Their
descriptions carry the Vietnamese phrases users type, as B7 `5-5` asks of every argument.

## Consequences

The tool description of B7 `5-5` is unchanged. The fake core already filters on both (it follows core). Signed-in
tools that rely on try-on (C10) can use `try_on` to offer only items that can be tried on.
