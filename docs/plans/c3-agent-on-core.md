# Plan: the assistant on the real core (roadmap C3, UC21, UC15, rev 2, 2026-12-01, approved; D5–D7 of section 8 stay open)

Design: B1 `UC21`; B2 `UC21`; B4 `faqs`, `1-2`; B5 `1-5`, `2-3`..`2-5`, `3-3`, `4-2`, `6-2`, `6-4`, `7-2`; B6 `2`,
`3-2`, `4-4`; B7 `4-2`, `4-4`, `4-5`; B8 S24, S25; ADRs 0002, 0004, 0016. Class and method names follow B6.
Needs C2 committed, its changes to the fake included (in progress while this was written).

## 1. core_api

| Layer | Content |
| --- | --- |
| Database | migration 0004: `faqs` as B4 (`id, question varchar(300), answer text, kind` CHECK FAQ, POLICY, `active` default true, `updated_at`; no `created_at`); columns depend on D1 |
| repositories | `FaqRepository`; `VariantRepository.get_many` (with product and category) |
| services | `FaqService` (`list(kind)`, `create`, `update`, `delete`); `CatalogService.get_variants`, `get_index_document`, `list_index_document_ids` (ADR 0004); `SettingsService.list_all`; `SeedService` loads FAQs and publishes events |
| api, public | `/admin/faqs` GET, POST; `/admin/faqs/{id}` PATCH, DELETE; Staff and Admin. `GET /faqs` for S25 (D2) |
| api, internal | prefix `/internal/v1`, router-wide `require_service_key`; routes of section 2 |
| config, compose | `INTERNAL_SERVICE_KEY` (the key core accepts); compose gives it and ai's `CORE_SERVICE_KEY` one value; `core-seed` also needs Redis |

Rules:
1. `X-Service-Key` is compared in constant time. Missing, wrong or no configured key: 401 `UNAUTHENTICATED`;
   production refuses to start without one. Not under the `/api/v1` rate limit; Caddy already answers 404 for
   `/internal/*`. A user token grants nothing here.
2. FAQ input: question 1–300 and answer 1–5000 characters (our bound: whole answers go into the model's context),
   not blank. PATCH changes only the fields sent. `GET /admin/faqs?kind=` answers `{items}`, unpaged (B6 returns a list).
3. Events go out in `UnitOfWork.after_commit` through `RedisStreamPublisher` (envelope and `traceparent` exist):

| Stream, type | Data | Writer in C3 | Later |
| --- | --- | --- | --- |
| `mirra:events:catalog`, `faq.changed` | `faq_id`, `change` (deactivating is UPDATED) | `FaqService`, seed (new rows) | |
| `mirra:events:catalog`, `product.changed` | `product_id`, `change` | seed (new products: CREATED) | product writes C8, prices C9 |
| `mirra:events:settings`, `settings.updated` | `key` | seed (new keys; drops ai's cached values) | `SettingsService.update` C9 |

4. Seed: 6 `policy_docs` (POLICY, title and content) and 14 `faqs` (FAQ) from `faq.json`, ids `seed_id("faq",
   slug or id)` as in the fixtures, all active. Shipping correction as `build_fixtures.py`: both flat-fee sentences
   replaced by the B5 `7-2` rules, each found exactly once or the seed stops before writing. FAQs are loaded only
   into an empty table: `core-seed` runs at every start and must not bring back deleted entries.

## 2. Internal API (response shapes: what the fake returns today)

| Route | Body and rules |
| --- | --- |
| `GET /settings` | `{settings: {key: value}}`, all 23 keys, stored value over default |
| `GET /variants?ids=` | `{items}` of exactly `variant_id, product_id, product_name, slot, color, size, effective_price, in_stock, published, try_on_enabled, tryon_image_url`; at most 30 ids; request order, each once; unknown or unpriced skipped; hidden ones `published=false`; bad id: `VALIDATION_ERROR` |
| `tryon_image_url` | ADR 0003: among the colour's and the colourless images FLAT_LAY first, then lowest `position`; public URL; null for ACCESSORY |
| `GET /index-documents/{type}` | `{ids}` of every product or FAQ, visible or not (`type` = PRODUCT, FAQ) |
| `GET /index-documents/{type}/{id}` | ADR 0004 body; product `visible` = PUBLISHED, `category` = name, `colors` distinct in SKU order; FAQ `visible` = active; gone: 404 `NOT_FOUND` |

`VariantInfo.from_core` rejects unknown keys, so an added field breaks ai_service: change both together.

## 3. ai_service

| Change | Why |
| --- | --- |
| `OutfitService._listed` orders results by the requested ids | core sorts `ids` by newest, the fake keeps request order; only the first 8 candidates reach the model, so on core they would be the newest, not the closest |
| `eval/dev_app`, `dev_worker`: `create_core(settings)`, else the fake. Real core: fake try-on and webcam providers stay, `HttpImageFetcher`, no `reindex_on_start` | the roadmap's combined dev start; a reindex of 213 documents must not block the first chat |
| `reindex_all` retries an `EmbeddingError` with bounded backoff, then fails | one rate-limit answer now aborts the whole rebuild |
| `HttpCoreApiClient.request` also sends the service key (only if D4 is accepted) | rate limit |
| `SearchProductsArgs`: `category` pattern, `color` and `size` length limits as core | core answers 422 where the fake finds nothing |
| Fake: add the 5 `shipping.*` settings; `/variants` returns each id once | parity |
| compose, `.env.example`, README: `CORE_API_BASE_URL=http://core-api:8000` (no `/api/v1`), `CORE_SERVICE_KEY`, wait for core; `e2e_identity.py` blanks the URL | wiring |

Already in place: `HttpCoreApiClient`, `CoreSettingsProvider` and both settings consumers, `IndexSyncConsumer`,
chat limits read from settings, `JWKS_URL` on core.

Index rebuild (owner's machine, D5): migrate, seed, `python -m ai_service.workers reindex`; it also removes fixture
documents. The fake dev app, `dev_worker` and the agent evaluation rewrite the same index from the fixtures, and
`dev_worker` also consumes core's events: never run it beside the real worker, and reindex after any of the three
(or give evaluation its own database).

## 4. Calls ai_service makes today

| Call | Caller | Real core |
| --- | --- | --- |
| JWKS `GET /.well-known/jwks.json` | token check | served (C1) |
| `GET /categories` | outfit, product draft | served (C2) |
| `GET /products` (filters, `ids`) | `search_products`, outfit | served (C2) |
| `GET /products/{slug}` | `get_product`, `recommend_size`, `start_tryon`, `add_to_cart`, page context, outfit | served (C2) |
| `GET /internal/v1/settings` | settings provider (service, worker) | **C3** |
| `GET /internal/v1/variants` | outfit, try-on jobs and runners, webcam | **C3** (try-on screens C10) |
| `GET /internal/v1/index-documents/{type}[/{id}]` | index sync, reindex | **C3** |
| `GET /cart`, `PUT /cart/items/{variant_id}` | `add_to_cart` | fake until C4 |
| `GET /orders`, `GET /orders/{code}` | `get_my_orders` | fake until C5 |
| `GET /admin/orders?status&q`, `POST /admin/orders/{id}/{action}` | `list_orders`, `update_order_status` | fake until C7 |
| `GET /admin/inventory?low_stock=true` | `low_stock` | fake until C7 |
| `GET /admin/reports/summary` | `sales_report` | fake until C9 |

On real core the later rows answer 404, which the agent reads as "not found". All four guest tools are fully
served in C3; signed-in tools are not, hence D3. A client mixing fake answers into real accounts is rejected. The
fake's `DELETE /cart/items/{id}` has no caller. Try-on and webcam providers stay fake (track P).

## 5. Contract tests

- `ai_service/tests/contract/`, marker `contract`; one fixture yields the target: `fake` always, `real`
  (`HttpCoreApiClient`) only when `CONTRACT_CORE_URL` and `CONTRACT_SERVICE_KEY` are set. Cases of later milestones
  are listed as fake-only and gain `real` with their milestone. Nothing is skipped.
- `scripts/contract_core.py` (pattern of `e2e_identity.py`): throwaway database, migrate, seed the zip, reproduce
  the fixtures' special rows by SQL (hidden product, try-on off, sold-out variants, one inactive FAQ), start core,
  run `pytest -m contract`; fails if no `real` case ran.
- Same ids on both sides, so cases compare the fixture products and FAQs: fields, prices, variants, `low_stock`,
  image paths, size chart, texts. Not compared: totals (23 against 193), default order, ratings, the injected
  description, image hosts, auth of internal routes (core's own tests).
- A difference found is fixed in core or the fake together with the adapter, in one commit (`core_api/CLAUDE.md`).
- CI: a `contract` job (both projects, Postgres, Redis, MinIO); it cannot be green before C2 D1 (D6).

## 6. web

S24 for guests (B8 S24, M-Chat): guest session in `X-Guest-Session`, conversation with the product page's context,
streamed answer, product cards, size and FAQ answers, suggestion chips, limit reached, unavailable
(`FEATURE_DISABLED`) and expired session. The size suggestion on S04b opens the chat on that product (no API of its
own). No outfit, confirm card or try-on button yet. S25: FAQ and policy page from `GET /faqs`. A07 stays in C8.

## 7. Tests and commits

| ID | Checks |
| --- | --- |
| AOC-01 | migration 0004 up, down, up; constraints |
| AOC-02 | admin FAQs: roles, validation, CRUD, one event per committed change, none after rollback; Redis away |
| AOC-03 | FAQ seed: 20 rows, ids as fixtures, correction, changed text stops it, second run adds nothing; seed events |
| AOC-04 | service key: right, wrong, missing, unset; user token refused; not rate limited |
| AOC-05..07 | settings; variants (every rule of section 2); index documents (list, hidden, inactive, deleted) |
| AOC-08, 09 | public FAQs show active ones only (D2); rate limit with and without the key (D4) |
| AOC-20..22 | ai: outfit order independent of core's; dev start picks the right core and fetcher; reindex retry |
| CON-01..06 | categories and list; detail; errors (404, 422); settings; variants; index documents |
| WAOC-01..04 | web: stream client; widget states and cards; FAQ page; browser, desktop and 390 px (APIs mocked) |
| E2E | one machine, no external call: seed, events reach the index (fake embedder), FAQ edit and delete follow |
| Demo (exit) | owner's keys: reindex, a guest asks on the web about a product, a size and a policy; an edited FAQ is used |

Commits, each green: ADRs and approval → outfit order fix → FAQ table, service, admin API and events → FAQ seed and
seed events → internal API → contract tests and fake parity → dev start and reindex retry → rate limit (D4) →
compose and docs → public FAQs (D2) → web chat → web FAQ page → progress. Contract tests green closes the milestone.

## 8. Conflicts, gaps and decisions

Decided by the owner on 2026-12-01: D1–D4 as proposed (ADR 0017 for D1, D2 and the shapes below, ADR 0018 for D4).
D5–D7:

| ID | Question | Proposal |
| --- | --- | --- |
| D1 | UC21.1 wants title and body in Vietnamese and English and a group (returns, shipping, payment, size, other); B4 `faqs` has neither, the seed's `topic` has other values (also try-on privacy, account) | B4 as it is: Vietnamese, no group; record in an ADR. Blocks migration 0004 |
| D2 | S25 shows FAQs, but B5 has no public endpoint | `GET /api/v1/faqs?kind=` → `{items: [{id, kind, question, answer, updated_at}]}`, active only; ADR. A static page would ignore Admin edits |
| D3 | A signed-in user's chat has tools core serves only in C4–C9. Roadmap: C4 and C5 exits use signed-in chat, C10 introduces it | C3: show the widget to guests only. Move signed-in chat to C4 (confirm card), the rest stays in C10 |
| D4 | All agent calls come from one address and share the 300/min public limit (B5 `1-5`); an outfit costs several calls | requests with a valid service key are not counted (no extra rights; the user token still decides); ADR |
| D5 | Reindex and the demo need the Gemini and chat keys; free-tier quota not verified; cost estimated under 0.01 USD per reindex | owner runs them; backlog that dead-letters on quota is repaired by `reindex` |
| D6 | C2 D1 (object storage image) is open and CI is red: no seeded core in CI | decide it now; until then contract tests run on the owner's machine and C3 is not "done" |
| D7 | Seed privacy policy omits that photos go to OpenAI moderation (ADR 0014) | seed as is; correct the text in C10 with the consent text |

Resolved by this plan (one ADR for the shapes; change if the owner disagrees):

| Found | Proposal |
| --- | --- |
| B5 `/variants` omits `variant_id` and an id limit; no response bodies for internal or FAQ routes (no openapi file) | the fake's shapes, 30 ids; ADR |
| B2 `UC21` embeds and writes the index inside the request; B3 and B6: core publishes, ai syncs | B3, B6 |
| Nothing writes products or settings before C8, C9, yet the roadmap lists their events in C3 | publish from the seed; later writers reuse it |
| B7 `6-4` says the Admin writes FAQs; UC21 and B5 allow Staff | B5; tool results stay wrapped as data |
| ADR 0016 says the fake supports the new filters; committed code at `6ea36b8` did not | C2's work in progress fixes it; check before C3 |
| Fake: request order for `ids`, 18 settings, one inactive FAQ | section 3; the contract script reproduces the inactive one |
| Containers: photo URLs use `127.0.0.1`, which ai containers cannot fetch (`tryon_image_url`) | host dev unaffected; give the worker a reachable media host in C10 |
| `update_order_status` needs `is_guest`, `payment.method`, `phone_call_checked` in the staff order list | requirement for the C7 plan |

## 9. Progress

2026-12-02: done and committed on the owner's machine (not pushed, so CI has not run).

- core_api: `faqs` with staff editing and the public list (ADR 0017), FAQ seed with the shipping correction, seed
  events, `/internal/v1` behind the service key, service requests out of the rate limit (ADR 0018). 380+ tests.
- ai_service: service key on public calls, search bounds as core, reindex retry, dev start on the real core,
  outfit candidates in search order, plain-text answers, sizes per colour, `original_price` on cards (ADR 0019),
  `on_sale` and `try_on` in `search_products` (ADR 0020). 902 tests.
- Contract tests: 156 cases, 74 of them against the real core, pass (`scripts/contract_core.py`).
- web: guest chat S24 (shared by the tabs of a browser, one answer at a time), FAQ page S25, English trade names
  first (ADR 0019), room for the chat from 1280 px. 353 unit and 98 browser tests.
- E2E on the owner's machine: the index rebuilt with Gemini embeddings (213 documents); a FAQ created, edited, hidden
  and deleted through the admin API reached the index within 2 s each time (8 of 8 checks). Three click tests in a
  real browser; their findings are fixed.
- Open: the CI contract job waits for the object storage decision (D6, C2 D1); the guest session limit of 10 per
  address and hour may be low behind shared mobile addresses (owner to decide before release).

