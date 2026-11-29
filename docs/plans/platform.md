# Plan: cost, settings and ai-worker (roadmap M4, rev 1, 2026-11-29)

Run under the owner's go-ahead for the whole roadmap. Design: B6 `2` (`SettingsProvider`, `StreamConsumer`),
`4-5` (`CostRecorder`, `CostGuard`, `PriceTable`), `7-2`; B7 `3-6`; B4 `ai-cost-records`; B5 `6-2`, `7-2`;
guardrail plan 2.2 (D10, D11); ADR 0010.

## 1. Files
- `migrations/versions/0004_create_ai_cost_records.py`, `models/ai_cost_record.py`,
  `repositories/ai_cost_record.py` (`AICostRecordRepository`, `SqlCostStore`), `repositories/checkpoint.py`.
- `core/cost.py` (`Feature`, `CostRef`, `PriceTable`, `CostStore`, `CostRecorder`, `CostGuard`),
  `core/settings_provider.py` (`SettingsProvider`, `StaticSettings`), `adapters/core_settings.py`.
- `composition.py` (builders shared by the API and the worker), `workers/settings_sync.py`,
  `workers/checkpoint_cleanup.py`, `workers/app.py`, `workers/__main__.py`, `eval/dev_worker.py`.

## 2. Behaviour
- Rows: CHAT once per agent run (summed token usage), GUARDRAIL per classifier call, EMBEDDING per embedding
  (tokens estimated as characters / 4). Recording never fails a user's request; errors are logged.
- Provider column: `<provider>:<model>`. Prices come from `AI_TOKEN_PRICES` (defaults: the two OpenAI models, from
  `docs/eval/2026-11-28-chat-llm-comparison.md`); unknown price -> NULL.
- `CostGuard`: month = calendar month in Vietnam; warning from 80 %; at 100 % `AI_BUDGET_EXCEEDED` for try-on,
  webcam and product drafts only.
- Settings: `/internal/v1/settings` cached in Redis, dropped on `settings.updated`; environment values are the
  fallback when core has no value or cannot be reached. Groups: `ai-service` (API) and `ai-worker`.
- Worker: `python -m ai_service.workers run|reindex|cleanup`. `run` = index sync, settings consumer, nightly
  checkpoint cleanup at 03:00 Vietnam time (APScheduler, D9).
- Cleanup: closed conversations lose their thread and open actions expire; other threads keep the newest checkpoint.
  Only rows older than the newest are deleted, so a running turn is not touched.

## 3. Tests
CO-01 migration; CO-02 PriceTable; CO-03 one turn writes CHAT, GUARDRAIL and EMBEDDING rows; CG-01 79/80/100 %;
ST-01 settings cache and refresh; CL-01 cleanup keeps one checkpoint and a waiting action still resumes;
CL-02 closed conversation; WK-01 worker handles events end to end and `reindex`.
