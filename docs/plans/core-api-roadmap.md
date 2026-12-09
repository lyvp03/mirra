# Roadmap: core_api, with the web built alongside (approved 2026-12-01)

Status: approved; the milestones run one after another. The owner is asked only when the code must differ from
the design, money or an outside account is needed, or only the owner can do a step. Milestone level: order,
scope and exit criteria only. Each milestone gets its own plan in `docs/plans/` before coding. `B1..B9` point to sections under `docs/design/`.
Sizes are relative (S, M, L). No dates: the deadline is not recorded yet (decision D1).

## 1. Starting point

- `ai_service` is complete apart from section 7. It reaches core only through `CoreApiClient`.
- `core_api/` and `web/` do not exist.
- `ai_service/src/ai_service/eval/fake_core_api.py` is the runnable form of what `ai_service` expects from core.
  Where B5 gives no response shape, the fake holds the assumption; a milestone plan that changes a shape changes
  the fake and the adapter with it.

| core must provide | Source | Milestone |
| --- | --- | --- |
| RS256 access tokens (`iss mirra-core`, `aud` with `mirra-ai`, `sub`, `role`, `email_verified`, `kid`), JWKS | B5 `2-2` | C1 |
| Public catalog: `/categories`, `/products` (with `ids`), `/products/{slug}` | B5 `3-2` | C2 |
| `/internal/v1/settings`, `/variants`, `/index-documents` (also as a list, ADR 0004), with `X-Service-Key` | B5 `4-2` | C3 |
| Events `mirra:events:catalog`, `mirra:events:settings`, carrying `traceparent` | B5 `6-2`, `6-4` | C3 |
| Cart; own orders | B5 `3-2` | C4, C5 |
| Staff orders and inventory | B5 `3-3` | C7 |
| Sales report; calls `ai_service` `/internal/v1/usage/summary` | B5 `3-4`, `4-3` | C9 |

Seed data (`mirra-data.zip`) disagrees with the design in two places, and the core seed must follow the design:
the FAQ states a flat shipping fee (see `scripts/build_fixtures.py`) and `settings.json` uses other key names than
B5 `7-2`. Product photos and the try-on reference image follow ADR 0003.

## 2. Way of working

Vertical slices: a milestone delivers the core endpoints, the web screens that use them, and moves `ai_service`
from the fake to the real core for that part. After every milestone there is something to demonstrate.

## 3. Order

```
C0 → C1 → C2 → C3 → C4 → C5 → C6
                          C5 → C7 → C9
                    C3 → C8
                    C3 → C10        all → C11
Track P (provider benchmark, ai_service): start now, independent of core.
```

## 4. Milestones

### C0 — Foundations of both new projects (M)
- core: `core_api/` (FastAPI, SQLAlchemy, Alembic on schema `core`, DB role `mirra_core` and a test database),
  its own copy of the base classes of B6 `2` (UnitOfWork, Repository, problem+json with B5 `7-1` codes,
  pagination, idempotency, streams, storage), rate limit, telemetry, `/health`, ruff, import-linter, pytest.
- web: `web/` (Next.js, Node 24), design tokens and base components of B8, bilingual text setup, lint, Playwright.
- Shared: compose services, CI jobs, `CLAUDE.md` updated (current phase, commands, rules for core and web).
- The existing dev database volume needs the new role created by hand: the init script only runs on an empty volume.
- Exit: both start with `docker compose`, CI green.

### C1 — Identity (L): UC01, UC02, UC03
- `users`, `auth_tokens`; auth endpoints and JWKS (B5 `3-1`); Argon2; RS256 with key rotation; refresh rotation
  with reuse detection (B5 `2-1`); login throttle; `core-worker` email consumer (a local mail catcher in dev);
  first Admin from environment variables.
- web: S11–S14.
- ai_service: `JWKS_URL` points at core.
- Exit: register, verify and log in on the web; `ai_service` accepts that token (try-on consent and quota answer).

### C2 — Catalog and seed (L): UC05
- `categories`, `size_charts`, `products`, `product_variants`, `product_images`, `promotions` (read), `settings`;
  `PriceCalculator`; seed command from the zip (B4 `8-3`: about 193 products, images into the `products` bucket),
  safe to run twice; public catalog and `/settings/public`.
- web: S01–S04b with the mobile versions.
- Exit: the real catalog browsable on desktop and mobile; filters and effective prices tested.

### C3 — The assistant on the real core (M): UC21, UC15
- `faqs` and its admin API; internal endpoints; events published after commit.
- **Contract tests**: the same assertions run against `FakeCoreApiClient` and against a running core.
- ai_service: use the real core; a dev start that combines the real core with the fake try-on and webcam
  providers (today only the fake-core dev app has them); rebuild the search index.
- web: chat widget S24 for guests (product and set cards, size, FAQ), S25.
- Exit: a guest chats on the web about real products; the contract tests pass on both.

### C4 — Profile, addresses, cart (M): UC04, UC06
- `/me`, addresses, `provinces` and `wards` (decision D3), `cart_items`, cart merge.
- web: S05, S06, S15, S16.
- Exit: the confirmation card in chat adds to the real cart (UC16).
- Chat opens to signed-in users here, with the confirmation card (owner, 2026-12-01; until then guests only).

### C5 — Checkout and orders, cash on delivery (L): UC07, UC09, UC10, UC29 — done 2026-12-03 (`c5-checkout-orders.md`)
- Quote, distance-tier shipping fee, `StockPolicy` with row locks, order codes, idempotent order placement,
  `OrderStateMachine` (B6 `3-3-1`), guest order token, ledger, order emails.
- web: S07, S09, S10, S17, S18.
- Exit: concurrent orders never oversell; every transition of the table tested; chat shows the customer's orders.

### C6 — VietQR payment (M): UC08, UC29 — done on the fake gateway 2026-12-04 (`c6-vietqr-payment.md`); live payOS check waits for D2
- payOS adapter (fake gateway first), signed and idempotent webhook, payment status over SSE, expiry job with
  reconciliation, late payment (B6 `5-2`).
- web: S08.
- Exit: a paid order moves on by itself; a lost webhook never cancels a paid order. Live check needs D2.

### C7 — Staff operations (M): UC19, UC20, UC23 — done 2026-12-04 (`c7-staff-operations.md`); admin click test waits for an Admin login
- Order transitions, refunds, stock list, adjustments and ledger.
- web: A01, A02, A05, A06.
- Exit: chat for staff works on real orders and stock (list, update with confirmation, low stock).

### C8 — Products and prices (M): UC17, UC18, UC22 — done 2026-12-05 (`c8-products-prices.md`); admin click test waits for an Admin login
- Product, variant and image management, try-on switch, publish rules, prices and promotions.
- web: A03, A04 (with the "draft from photos" button calling `ai_service`), A07.
- Exit: an edit reaches the assistant's search within a minute.

### C9 — Administration (M): UC24–UC27, UC11 — done 2026-12-05 (`c9-administration.md`)
- Settings editor with history and per-key validation, customers, staff invitations, reports with CSV and the AI
  usage numbers, reviews.
- web: A08–A11, S19.
- Exit: a changed setting takes effect in both services without a restart.

### C10 — AI screens (M): UC12–UC14, UC28, UC30–UC33 — done on the fake providers 2026-12-05 (`c10-ai-screens.md`)
- web only: S20–S23 (consent, photo try-on and video, webcam, history), A12.
- The consent text must say that photos are sent to OpenAI for moderation (ADR 0014); bump `tryon.terms_version`.
- Exit: the whole try-on flow on the web with the fake providers, real ones once track P is done.

### C11 — Release (M) — assistant steps done 2026-12-05 (`c11-release.md`); server, accounts and the staging run wait for the owner
- Production compose with TLS, images in a registry, deploy steps (B3 `5-3`), nightly backup (B6 `3-5`).
- Coverage ≥ 70 % for core domain and services, contract tests, k6 scenarios and Playwright flows on staging,
  NFR check (B9).

## 5. Definition of done (every milestone)

Plan approved → tests first → tests, ruff, import-linter, web lint and build green, with output reported →
contract tests green for what touches `ai_service` → every deviation approved and recorded in `docs/adr/` →
Conventional Commits.

## 6. If time runs short

Cut in this order. These use cases are marked as extensions in B1: UC28 screen (Langfuse covers the demo), UC26
reports, UC18 button, UC13 video screen, UC11 reviews, UC03 forgotten password. After that, release extras
(automatic backup, load tests). Everything else is MVP in B1: dropping it is a scope change to agree with the
supervisor.

## 7. Parked in ai_service, to come back to

| Item | Needed before |
| --- | --- |
| Track P: providers chosen on 2026-12-03 (ADR 0023: Decart for the webcam, FASHN for photo and video; `docs/plans/track-p-providers.md`). Decart reports no used seconds (browser figure, capped by the token); FASHN swaps a full outfit in one run. Left: the B9 benchmark numbers once the keys and the FASHN top-up exist | C10 |
| Review the evaluation cases, run the frozen test split, 20 % human re-scoring, end-to-end cases, 20 outfit requests | The thesis results |
| Evaluation harness judges empty answers of blocked turns; the scope check sometimes refuses a staff stock question; English questions sometimes answered in Vietnamese | Fixed 2026-12-09 (ADR 0032); the frozen test run measures the effect |
| First-token latency (NFR03; options in the evaluation report) | C11 |
| Load run on staging | C11 |
| `IdempotencyStore` methods are `get`/`put`; B6 `2` says `get`/`save` with a scope | C11 |
| **CI is red** (deferred by the owner, 2026-11-30): the "Start MinIO" step fails and `minio/minio` is no longer on Docker Hub, so the integration tests do not run in CI, and a machine without the cached image cannot start the stack. Replacing the image departs from B3 `5-2` and needs an ADR | C0 (its exit is a green CI) |

## 8. Decisions needed

| ID | Question | Proposal | Needed by |
| --- | --- | --- | --- |
| D1 | Deadline | Give the date, so the order and the cut list can be fixed | Now |
| D2 | payOS account | Owner registers; fake gateway until then | C6 |
| D3 | Data of provinces and wards with centre coordinates | Official administrative list plus a coordinate source, both recorded in an ADR | C4 |
| D4 | B8 mockups live in an online canvas, not in the repository | Export the screens as images into the repository, or give access | C0 (web) |
| D5 | The B5 file `mirra-openapi.yaml` is not in the repository | Dropped 2026-12-09: the generated documents in `docs/api/` replace it (ADR 0031) | C0 |
| D6 | E-mail provider for production | Any SMTP service; decide at release | C11 |
| D7 | Server and domain | Decide at release; staging is needed for the load tests | C11 |
