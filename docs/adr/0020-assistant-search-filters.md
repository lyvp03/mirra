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

## Addition (2026-12-14): the category argument names every category

A customer who had been shown five dresses asked "túi nào hợp với váy đầu tiên". The model called
`search_products` with the query "túi đi tiệc thanh lịch phối với Adele Midi Dress màu Trắng hoặc Be", no
category and the default limit of 5; the semantic search matched the dress by its name, and the card showed that
dress, two bags and two more dresses beside an answer that recommended one bag. The model could not have
filtered: the description of `category` gave three example slugs (B7 `4-4` gives two), none of them the bags.

The description now lists the ten slugs of the catalogue (ADR 0003) and says when to set one: whenever one kind
of item is asked for, also when it must go with a product already chosen, and then without that product's name
in `query`. A unit test holds the list against the categories of the fixture catalogue. The tool description
and the `query` description of B7 `5-5` are unchanged. Checked with the real model on the same two questions:
the card held bags only (Birdie Bag, Hana Tote).

Two things stay as designed. The card of an answer holds every product the tool returned, not only the ones the
text recommends (B7 `4-3`). And the category is applied after the semantic search (B7 `4-5`), over its 30
candidates: of the 8 bags of the shop, 2 were among them.
