# ADR 0045: the agent advises like a stylist instead of listing products

- Status: **accepted** (owner, 2026-12-23: "giọng tư vấn cũng k giống tư vấn lắm, chỉ như liệt kê thôi", then
  "sửa prompt theo đề xuất đi").
- Context: B7 5-3 (`base.md` text; already sharpened by ADRs 0019 and 0032), `agent/prompts/outfit.md` (plan
  `docs/plans/outfit.md`).

## Context

Replies read like a catalogue: three product names with their material and price, which the product cards
under the reply already show, no reason tied to the occasion, no question about what the customer wants. The
base prompt only asks for "warm, concise and practical", with nothing on how to advise. Outfit reasons were one
sentence about colour, material and shape, so every set said the same occasion.

## Decision

1. `base.md` gets a section "How to advise" (departs from the B7 5-3 text by adding to it; no rule is removed):
   one clear pick with the reason tied to what the customer said, at most one alternative; no reading out of
   price, sizes or stock that the cards carry (unless asked, or decisive); an open request gets a first
   suggestion and one sharpening question; sets and cards shown are not repeated in words; a next step to end.
2. Its example gets a second one, an advice answer. Names in the examples are marked as placeholders, so the
   model does not name a product no tool returned. "Facts come from tools" is unchanged: amounts, when said,
   are still quoted as given.
3. `outfit.md` asks for one or two sentences (at most 30 words, under 190 characters, below the service's 200
   character limit) on why the two pieces complete each other and whom the set suits, a different reason for
   each set.

## Consequences

- Replies are somewhat longer (still plain text, still 1-4 short sentences in the usual case) and end with a
  question more often.
- Not measured yet: the unit tests check the prompt text only. The agent evaluation (B7 7, B9) has to be run
  against a real model to see whether tone and the scope and fact rules hold; it costs API calls, so it is the
  owner's call when to run it.
