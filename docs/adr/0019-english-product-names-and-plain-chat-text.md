# ADR 0019: English trade names first, plain chat text, and the original price on chat cards

- Status: accepted (owner, 2026-12-02)
- Affects: B7 `4-3` (`ProductCardItem`), B7 `5-3` (base prompt text), B8 product screens and S24

## Context

A click test of the web and the guest chat found:

- The web showed `name_vi` (e.g. "Chân Váy Mini Bí Bồng") as a product's name in Vietnamese, while the assistant
  named it "Poppy Skirt". B4 `products` defines `name` as the English trade name and `name_vi` as a secondary display
  name for search; the base prompt of B7 `5-3` says product names are in Vietnamese.
- The model answered with Markdown marks (`**…**`, `- `), which the chat shows as typed, because model text is never
  rendered as HTML.
- Chat product cards carried only the effective price, while S24 shows the original price struck through on sale.

## Decision

1. A product's main name is its English trade name `name`, in both languages of the web and in the assistant's
   answers (owner). `name_vi` is a secondary line where the screen has room, and stays in search and in what the
   model reads. The sentence of the B7 `5-3` prompt about Vietnamese names is replaced accordingly.
2. The base prompt tells the assistant to answer in plain text without Markdown; line breaks are allowed.
3. `ProductCardItem` gains `original_price` (core's price before promotions; equal to `price` without a sale). Cards
   saved before it lack the field, so the web reads it as optional.

## Alternatives rejected

- Vietnamese names first: the owner wants the trade names, as B4 defines them.
- Rendering a subset of Markdown in the chat: more code that handles untrusted text, for little gain.

## Consequences

The prompt version hash changes (traces show a new version). The agent evaluation datasets use no product names in
their expectations, so they are unchanged.
