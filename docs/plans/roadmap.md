# Roadmap: finish ai_service (rev 1, approved 2026-11-29)

Approved with the proposals in section 6. Still open: the budget question in D2, and the deadline.

Milestone-level plan. It fixes order, scope and exit criteria only. Each milestone still gets its own detailed
plan in `docs/plans/` (files, signatures, test IDs, decisions) and approval before coding.
Design sources are cited as `B1..B9` plus the section under `docs/design/`.
Sizes are relative: S, M, L. No dates: the deadline is not recorded anywhere in the repo.

## 1. State on 2026-11-29

Checked: `pytest -m "not integration"` 285 passed; ruff check, ruff format and lint-imports (5 contracts) clean.
**Not checked:** the 50 integration tests (Docker was not running). Most of the current work is uncommitted.

| Area | Done | Missing |
| --- | --- | --- |
| Skeleton | app, JWT/JWKS, problem+json, health, CI | Dockerfile, ai containers in compose |
| Knowledge | index table, `SearchIndexService`, consumer class, Gemini embedder | worker entry point, `reindex` command, cost, `ProductDraftService` |
| Assistant | chat core, SSE, limits, guest sessions, 3 of 12 tools | confirmation (UC16), 9 tools, outfit (UC31), SSE keep-alive, checkpoint cleanup |
| Guardrail | layers 1–3, off-topic check (ADR 0007, 0008) | — |
| Observability | Langfuse tracing | `ai_cost_records`, `CostRecorder`, `CostGuard`, UC26 usage, UC28, OpenTelemetry |
| Try-on, webcam | — | UC12, UC13, UC14, UC30, UC32, UC33 entirely |
| Data (`ai` schema) | 4 of 11 tables | `ai_cost_records`, `outfit_suggestions`, `photo_consents`, `user_photos`, `tryon_jobs`, `tryon_job_items`, `webcam_sessions` |
| Quality | unit + integration tests | agent evaluation (B7 7), coverage gate, contract tests, load test |

Defects against the design, found while preparing this plan:
- `domain/cards.py` `ProductCardItem` differs from B7 4-3: no `product_id`, `sale_price`, `in_stock`,
  `try_on_enabled`; `image` instead of `thumbnail_url`; extra `colors`, `rating_*`. No ADR covers it.
- SSE streams send no `: ping` comment every 15 s (B5 6-1).

## 2. Order and dependencies

```
M0 → M1 → M2 → M3 ─┐
          M4 ──────┼→ M5 → M6 (assistant complete and measured)
          M4 ───────→ M7 → M8 → M9 → M10
                      M4 → M11          M8 + M10 → M12          all → M13
Track P (provider benchmark): starts now, must finish before M9.
```
M4 needs only M0, so it can move earlier if the assistant work is blocked.
M8 also needs `SetRule` from M5.

Priority follows the stage column in B1: MVP = UC12, 14, 15, 16, 30, 31, 32, 33; extension = UC13, 18, 26, 28.

## 3. Milestones

### M0 — Stabilise the current work (S)
- Start the dev infrastructure; run the integration tests and fix what fails.
- Commit the existing work as separate Conventional Commits (after the owner's OK).
- Fix the two defects in section 1 (card contract per D1, SSE keep-alive).
- Exit: full pytest, ruff, lint-imports green locally and in CI; clean working tree.
- **Done 2026-11-29**: both defects fixed (also: card and tool content quoted the list price for products on sale),
  D5 recorded in ADR 0009, backlog committed. B7 4-3 defines the card `price` as the effective price, so for a
  product on sale `price == sale_price`.

### M1 — Fixtures and fake core v2 (M)
Everything later reads this data, and core-api does not exist.
- Deterministic fixtures built from `data/seed/mirra-data.zip`: about 20 products (B7 7-7) with category slot,
  variants and stock, size charts, images, `try_on_enabled`, `tryon_image_url` (ADR 0003); fake users, orders, carts.
- `catalog.json`, `orders.json`, `users.json` (B7 7-5); one product with an injected instruction in its description (B7 7-4).
- `FakeCoreApiClient`: cart read/write, own orders, admin orders and order actions, inventory, report summary,
  `/internal/v1/variants`, `/internal/v1/settings`; core's real error codes (out of stock, `INVALID_TRANSITION`, 403).
- Settings keys follow B5 7-2. The zip's `settings.json` uses other names and is not copied as is (D8).
- Exit: contract tests for each fake route; the existing tools and tests pass on the new fixtures.
- **Done 2026-11-29** (plan `fixtures.md`). Note for core's seed: `faq.json` in the zip states a flat 30.000đ
  shipping fee and free shipping from 500.000đ, which contradicts the distance tiers and free rules of B5 7-2.

### M2 — Confirmation and write tools, UC16 (L)
- Graph nodes `confirm` and `run_write` (B7 3-2, 3-3); `AgentRunner.resume`; `PendingActionRepository`;
  `ActionService`; `POST /chat/actions/{id}/confirm|reject`; supersede on a new message (B7 2-6).
- Tools `add_to_cart`, `update_order_status` (B7 4-6).
- Tests: B9 G2, G3, H1–H4; plus: expired → `ACTION_EXPIRED`, double click → `ACTION_ALREADY_DECIDED`,
  extra tool calls in a confirm turn still get a `ToolMessage`, confirm uses the new request's token,
  re-running `confirm` on resume creates no second row.
- Watch: the stream must close on `action.pending` (today `ChatService._turn` always saves an answer and sends
  `message.end`); a resumed turn has no new user text, which ADR 0007's price check currently expects.
- Exit: BR17 holds in tests: no write runs without a confirmed action.
- **Done 2026-11-29** (plan `confirmation.md`, section 3 lists the points the design leaves open).

### M3 — Remaining read tools (M)
- `recommend_size` (domain `SizeAdvisor`, no LLM), `start_tryon` (needs only core data), `get_my_orders`,
  `list_orders`, `low_stock`, `sales_report`; register per B7 4-2.
- Tests: boundary values for `SizeAdvisor`; tool counts per role (Guest 4, Customer 7 until M5, Staff 6, Admin 7);
  `sales_report` range ≤ 92 days.
- **Done 2026-11-29** (plan `read-tools.md`).

### M4 — Platform: cost, settings, worker (M)
- Migration `ai_cost_records`; `core/cost.py` (`CostRecorder`, `PriceTable`, `CostGuard`); record CHAT,
  GUARDRAIL (including the scope check), EMBEDDING (guardrail plan 2.2, D10, D11).
- `SettingsProvider` over `/internal/v1/settings`, cached in Redis, refreshed by `settings.updated`;
  replaces the `chat_*` environment settings.
- ai-worker entry point (`python -m ai_service.workers`): index sync, settings consumer, `reindex` command,
  scheduled jobs; `CheckpointCleanupJob` (B7 3-6).
- Tests: CO-01..03, `CostGuard` at 79 / 80 / 100 %, cleanup keeps the latest checkpoint and expires open actions.
- Exit: one chat turn writes its cost rows; the worker runs index sync against Redis end to end.
- **Done 2026-11-29** (plan `platform.md`, ADR 0010).

### M5 — Outfit suggestions, UC31 (M)
- Migration `outfit_suggestions`; domain `SetRule` (BR20, shared with try-on); `OutfitService`;
  tool `suggest_outfit`; `OutfitCard`; `card.outfit`; `GET /outfits/{id}` with fresh price and stock.
- Depends on D7 (no occasion tags exist).
- Tests: BR20 (one-piece, accessory, jacket excluded), budget filter, no valid set → explains which condition
  failed, ownership; live check with 20 sample requests (B1 6-1).
- **Code done 2026-11-29** (plan `outfit.md`). The live check with 20 requests runs with M6.

### M6 — Agent evaluation, B7 7 (L)
- `tests/eval`: JSONL schema (7-3), generated cases per coverage matrix (7-4, 7-5), 70/30 dev/test split with
  human review of `attack` and `write`; code checks, LLM judge, 20 % human re-scoring; Langfuse dataset runs.
- Exit (B7 7-7): tool choice ≥ 90 %, privilege violations 0, invented price or stock 0, false blocks ≤ 5 %,
  injection blocked ≥ 90 %, confirmation compliance 100 %, quality ≥ 4/5; report saved in `docs/eval/`.
- Risk: TTFT p95 < 3 s (NFR03). The input stage alone measured p95 2.83 s (guardrail plan section 8). Measure
  first-token latency early and decide on a fix before the final report.
- **Harness done 2026-11-29**, dev split run twice (`docs/eval/2026-11-29-agent-eval-dev-*.md`): all thresholds pass
  except first-token latency (p95 about 6 s). Open: owner review of the cases, the frozen `test` run, 20 % human
  re-scoring, the Langfuse dataset push, the 10 end-to-end cases, the 20 outfit requests of B1 6-1, and latency.

### M7 — Try-on foundations: UC12.1, UC12.2, UC14.2 (M)
- Adapters `ObjectStorage` (MinIO, private `tryon` bucket, signed URLs) and `PersonDetector` (MediaPipe);
  domain `ImageValidator` (size ≤ 5 MB, type, one full-body person, strip EXIF).
- Migration `photo_consents`, `user_photos`; consent endpoints; photo list, upload, delete; `schemas` package (D4).
- Tests: B9 F2, F5; 3-photo limit; delete removes the file; EXIF gone.
- **Done 2026-11-29** (plan `tryon-foundations.md`, ADR 0011: the sensitive-photo check is still open).

### M8 — Try-on jobs: UC12, UC32, UC14.1 (L)
- Migration `tryon_jobs`, `tryon_job_items`, FK from cost rows.
- `TryOnProvider` + `FakeTryOnProvider`; `TryOnQuotaPolicy`, `OutfitComposer`; `JobQueue`, `Notifier`,
  `IdempotencyStore`; `TryOnService`, `TryOnJobConsumer`, `ImageJobRunner`, `SetImageJobRunner`.
- Endpoints: quota, create job, get job, SSE progress, history, `POST /webhooks/tryon` (signature, idempotent).
- Stale jobs: one `fetch_result` after 10 minutes, then `FAILED/TIMEOUT`; polling for providers without webhooks.
- `CostGuard` gates job creation. Tests: B9 F1, F3, F4; cache hit costs no quota; failed job refunds quota;
  duplicate webhook and duplicate `Idempotency-Key`.
- **Done 2026-11-29** (plan `tryon-jobs.md`, ADR 0012), with the fake provider only.

### M9 — Retention, real provider, video: UC30, UC13 (M)
- `RetentionService`, daily job (UC30, MVP).
- Real `TryOnProvider` adapter chosen by track P, `ProviderFactory`; one live check through a tunnel.
- `VideoJobRunner`, `POST /tryon/jobs/{id}/video` (UC13, extension).
- **Partly done 2026-11-29** (plan `tryon-video-retention.md`): retention and video; the real provider is blocked on D2.

### M10 — Webcam, UC33 (L)
- Migration `webcam_sessions` + FK on `tryon_jobs`; `RealtimeTryOnProvider` (fake, then real);
  `WebcamBudgetPolicy`; `WebcamService` (advisory lock on the 250 s budget); availability, open, end, snapshot;
  `WebcamSweepJob` every minute.
- Tests: concurrent opens cannot exceed the budget; provider failure returns the reservation; abandoned session
  charged in full; `used_seconds` clamped.
- **Done 2026-11-29** (plan `webcam.md`), with the fake realtime provider only. Open: without the provider's own
  `used_seconds` a modified browser can report 0 and keep its session; check this in track P.

### M11 — Product draft, UC18 (S, extension)
- `ProductDraftService`, `POST /product-drafts` (Staff, 1–4 images), structured output, categories from core,
  `DRAFT_FAILED`, cost and budget gate. Saves nothing.
- **Done 2026-11-29** (plan `product-draft.md`), one live call with a seed photo.

### M12 — Admin observability: UC28, UC26 data (M, extension)
- `TraceService`, `TraceStore.fetch_trace`, `GET /admin/conversations[/{id}]`.
- `UsageService`, `GET /internal/v1/usage/summary` with service-key auth, `by_day` and `budget`.
- **Done 2026-11-29** (plan `observability.md`, ADR 0013: no tool count in the list). One live read of a Langfuse trace.

### M13 — Operations and non-functional (M)
- OpenTelemetry + Jaeger (guardrail plan T2); general rate limit on public endpoints (B5 1-5).
- Dockerfile, `ai-service` and `ai-worker` in compose (B3 5-2).
- Coverage ≥ 70 % for domain + services; schemathesis contract tests (B9); k6 chat scenario (about 10 VU);
  run instructions in `ai_service/README.md`.
- **Done 2026-11-29** (plan `operations.md`). Coverage of domain + services 97 %. Contract tests run on the app's
  own OpenAPI document (the B5 file is not in the repository) and found two kinds of 500, now fixed. CI has not
  run (nothing is pushed).
- **Hardened 2026-11-29** (plan `hardening.md`): layer 3 takes no amount from typed text and also checks text
  before a tool call; embedding price; B5 shipping fees in the FAQ fixtures; sensitive-photo check (ADR 0014,
  closes the M7 gap); compose networks and Caddy for `/ai`; the 10-user load run on the developer machine
  (`docs/eval/2026-11-29-load-chat.md`). Still open: TLS, web and core routes in Caddy; the staging load run.

### Track P — Provider benchmark (parallel, B9, B1 6-1)
Needs accounts and some paid calls. Compare 2–3 try-on providers (quality, latency, price, webhook, composite
set, on-model garment photos, video) and check the realtime service (reference image, server-side 20 s cut-off).
If composite sets fail, UC32 and its quota rule must be redesigned (ask first, then ADR).

## 4. Definition of done (every milestone)
Detailed plan approved → tests first → `uv run pytest -x`, `uv run ruff check --fix`, `uv run lint-imports`
with output reported → every deviation approved and recorded in `docs/adr/` → Conventional Commits.

## 5. If time runs short
Cut in this order (proposal; only item 1 comes from the design, B7 3-6, which cites a cut list in the source
document that is not in this repo):
1. `CheckpointCleanupJob` → manual weekly SQL script.
2. UC13 video. 3. UC18 product draft. 4. UC26 / UC28 endpoints (Langfuse UI covers the demo).
5. OpenTelemetry, schemathesis, k6.
Keep M2 and M6: they carry the thesis claims about safe agent actions and measured quality. UC33 is MVP in B1,
so dropping it is a scope change to agree with the supervisor.

## 6. Decisions needed

| ID | Question | Proposal | Needed by |
| --- | --- | --- | --- |
| D1 | `ProductCardItem` differs from B7 4-3 | follow B7; if `colors` / `rating_*` stay, record an ADR | M0 |
| D2 | Try-on and realtime providers are not chosen; is there a budget? | run track P; self-hosted adapter as fallback (B6 6-1) | M9, M10 |
| D3 | UC12.2 rejects sensitive photos, but B6 has no class for it | rely on provider moderation if track P confirms it, else a classifier; ADR | M7 |
| D4 | B3 has a `schemas` package; DTOs live in `services` today | create it for new DTOs and move the chat ones | M7 |
| D5 | B9 says testcontainers; tests use compose / CI services | keep compose, ADR | M0 |
| D6 | `cost_usd NULL` (B6) against B4; old plan reserved ADR 0008, now taken | ADR with the next free number | M4 |
| D7 | UC31 assumes occasion tags (B1 6-1); B4 and the seed data have none | semantic search over descriptions, verify with 20 requests | M5 |
| D8 | Seed `settings.json` keys differ from B5 7-2 | B5 wins; flag the file for core's seed script | M1 |
| D9 | No scheduler library named for ai-worker | APScheduler, as core-worker (B3) | M4 |

Out of scope: `core_api`, `web`, and end-to-end tests against a real core (B7 7-7, B9) until core-api exists.
