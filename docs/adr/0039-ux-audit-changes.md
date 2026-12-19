# ADR 0039: UX audit changes that depart from the design docs

- Status: accepted (owner's request of 2026-12-19: apply every finding of the UX/UI audit, including the ones
  that depart from `docs/design/`).
- Context: the audit measured type sizes, alignment and hit areas on the running shop at 360-1536 px. Most
  findings fit the design tokens; the ones below do not, so they are recorded here. `docs/design/` is not changed.

## Decision

1. **Control height (F22).** Two tokens, `--control-h` (44 px) and `--control-h-compact` (36 px), with the
   utilities `h-control`, `h-control-sm`, `size-control` and so on. Buttons, inputs and the filter toolbar use
   44 px on touch widths and the compact height from `lg` (not `md`: a tablet is a touch device).
2. **Product card (F06).** The brand line "Mirra" and the "Thu do AI" badge are gone from the listing card, since
   they repeat on every card. The badge stays on the product page.
3. **Footer slogan (F04).** Shown on the home page only.
4. **Product page on a phone (F09).** The "Them vao gio" and "Mua ngay" buttons sit in a bar fixed to the bottom
   edge below `md`; the chat launcher lifts above it through `--bottom-bar`.
5. **Type scale (F14, F28).** `micro` 11 to 12 px and `caption` 12 to 13 px. Errors, hints, warnings and
   explanations use `small` (14 px) instead of `caption`. On the product page the name is `title` (28 px on a
   desktop), the price `section` (24 px) and the breadcrumb `small`.
6. **Weight rule (F30).** Headings (`h1`-`h3`, dialog titles) are medium (500), as `globals.css` sets them; no
   heading carries `font-semibold`. Semibold is for figures (prices, totals, codes, stock), small badges, the
   active tab and uppercase labels.
7. **Home page (F28).** The small label above the hero title is `small` (14 px), so the page has one step less
   next to the 12 px promo bar.
8. **Size chart (S04b)** opens as a centred dialog and the gallery shows one photo at a time: see ADR 0037.

## Consequences

- B8 names `micro` as 11 px and `caption` as 12 px; the web now differs by one pixel each.
- The promo bar keeps running under `prefers-reduced-motion` (ADR 0034 stands); it now also pauses on focus
  and while a finger is held on it.
