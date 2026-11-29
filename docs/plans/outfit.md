# Plan: outfit suggestions, UC31 (roadmap M5, rev 1, 2026-11-29)

Run under the owner's go-ahead for the whole roadmap. Design: B1 `UC31`, BR20; B2 `UC31`; B6 `4-1`
(`OutfitService`, `SuggestOutfitTool`); B7 `4-2..4-4`; B4 `outfit-suggestions`; B5 `4-1`, `5-2`.

## 1. Files
`domain/outfit.py` (`VariantInfo`, `SetRule`, `OutfitRequest`, `OutfitSuggester`), `domain/cards.py`
(`OutfitCard`), migration 0005, `models/outfit_suggestion.py`, `repositories/outfit_suggestion.py`,
`services/outfit.py` (`OutfitService`), `agent/tools/outfit.py`, `agent/prompts/outfit.md`, `api/outfits.py`.

## 2. Flow
Anchor (slug + color, as B7 4-4 requires) → its slot must be TOP or BOTTOM → semantic search for the other slot,
topped up from that slot's categories → core `/internal/v1/variants` for slot, price, stock, try-on → budget →
the model picks up to 3 partners and writes one reason each → save → `card.outfit`.
BR20 is enforced by code (`SetRule`); the model only chooses among valid candidates.

## 3. Points the design leaves open
1. **No occasion tags** (D7): the occasion goes into the search text and the prompt.
2. **A request without a named item** ("phối một set đi làm"): the tool needs `slug` and `color` (B7), so the agent
   first searches for an anchor; the tool description says so.
3. **Swapping an item** (UC31 step 5): partners already suggested for this anchor in the conversation come last.
4. **Reasons** containing a price, or too long, or a failing model, are replaced by a fixed sentence.
5. The saved snapshot keeps slug, name, color and image next to the variant ids, so `GET /outfits/{id}` can redraw
   a card whose product was hidden since. Price and stock are always read fresh.
6. `ix_outfit_suggestions_conversation_id` is added (not in B4 8-1) for point 3.

## 4. Tests
OF-01 `SetRule`; OF-02 budget, stock, try-on and slot filters; OF-03 one-piece / accessory / jacket anchors;
OF-04 model choice validated, fallback reason; OF-05 swapping prefers new partners; OF-06 no valid set names the
unmet condition; OF-07 `GET /outfits/{id}` ownership and fresh stock; OF-08 chat turn emits `card.outfit` (B9 F4 part).
A live check with 20 sample requests (B1 6-1) uses the real models: see `docs/eval/`.
