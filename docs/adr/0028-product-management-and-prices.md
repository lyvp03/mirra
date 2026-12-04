# ADR 0028: product management, publishing, try-on switch and promotions (C8)

- Status: accepted by default (owner asked to continue past C7 on 2026-12-04; open to veto). Plan
  `docs/plans/c8-products-prices.md` rev 1.
- Context: B1 `UC17`, `UC22`; B2 `UC17`, `UC18`, `UC22`; B4 `products`, `product-variants`, `product-images`,
  `promotions`, `8-2`; B5 `3-3`, `3-4`, `6-2`, `7-1`; B6 `3-2`; B8 A03, A04, A07; ADRs 0003, 0016, 0019, 0021, 0027.

## Decisions

The nineteen decisions D1–D19 of the plan's section 9 are adopted as written there. The ones that depart from or add to
the design:

- **A07 is the FAQ screen** (B8); promotions live inside the product editor A04 (D1).
- **Publishing**: the Admin's first publish goes through `PUT /admin/products/{id}/price {publish: true}`; Staff hide and
  show a priced product with `PATCH status`; a product is publishable with a price, a variant and a photo of one of its
  colours (or of every colour); removing the last variant or photo of a published product is refused; the error is
  `NOT_PUBLISHABLE` with `extensions.missing` (B2's `MISSING_FIELDS` is not used) (D2, D3).
- **Try-on** stays one flag per product (B4, B5) though B1 UC17.4 speaks per colour: enabling needs a reference photo for
  every colour (FLAT_LAY, else the first MODEL photo, ADR 0003); a colour added later is allowed but not tryable until it
  has a photo; deleting the last reference of a colour while the flag is on is refused; an ACCESSORY category turns it
  off (D4).
- **Deleting** a product or variant with order lines or ledger rows is refused with `PRODUCT_HAS_ORDERS` (D5).
- **Images** are refused, never cropped, unless 4:5 ±1 % and at least 480×600; they are re-encoded to WebP without
  metadata under a random key; at most 10 per colour (D9).
- **Promotions** are a fixed sale price per product with half-open, non-overlapping windows; an ended one is read-only
  (D15).
- **Events**: `product.changed` only when the index document or visibility changes; prices, promotions, photos, try-on,
  SKU, weight and stock send none (D16).
- **Audit** is a structured log line per write plus the ledger's `actor_id`; no column (D17).
- New routes beyond B5: `GET /admin/size-charts`; `GET /admin/products` filters `q, category, status, priced` (D14, D19).
- `ProductDraft` gains an optional `name_vi` (D12); tags from the draft are not stored (D11).

## Consequences

- B4 is unchanged; B5 gains the shapes `AdminProductRow`, `AdminProduct`, `PromotionOut` and two routes.
- core_api gains the `python-multipart` and `pillow` dependencies.
- Size-chart editing and the AI usage reports stay with C9.
