# Plan: AI product draft, UC18 (roadmap M11, rev 1, 2026-11-29)

Run under the owner's go-ahead for the whole roadmap. Design: B6 `4-4`; B5 `4-1`, `7-1`; B2 `UC18`; B4 `products`.

## 1. Files
`services/product_draft.py` (`ProductDraftService.generate(images, note, actor) -> ProductDraft`),
`schemas/product_draft.py`, `api/product_drafts.py` (`POST /product-drafts`),
`agent/prompts/product_draft.md`, `ImageValidator.for_model`, LLM purpose `draft` (the chat model).

## 2. Points the design leaves open
1. Response fields: `name`, `description`, `material`, `suggested_category {slug, name}`, `colors`, `tags`,
   `ai_generated`. Text is Vietnamese except `name`, which follows B4 (English "Lily Mini Dress" form).
2. Multipart fields `images` (1–4) and `note` (optional, at most 1000 characters).
3. Staff and Admin may call it (B2 `UC18`).
4. Images are sent to the model as JPEG, longest side at most 1536 px, without metadata.
5. Any model failure or output outside the schema is `DRAFT_FAILED`; tokens already used are still recorded.
6. No price, stock or size is ever drafted. Nothing is saved.

## 3. Tests
PD-01 happy path (images, categories, cost, nothing saved); PD-02 bad output and model errors; PD-03 roles;
PD-04 image and note limits; PD-05 AI budget. One live call checks the real model accepts the request.
