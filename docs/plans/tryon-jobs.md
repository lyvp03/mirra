# Plan: try-on jobs, UC12, UC32, UC14.1 (roadmap M8, rev 1, 2026-11-29)

Run under the owner's go-ahead for the whole roadmap. Design: B6 `4-2`, `5-4`, `2` (`JobQueue`, `Notifier`,
`IdempotencyStore`); B5 `1-5`, `4-1`, `5-3`, `6-1..6-3`; B4 `tryon-jobs`, `tryon-job-items`; B1 `UC32`; ADR 0012.

## 1. Files
`domain/tryon.py` (`JobKind`, `JobStatus`, `QuotaLimits`, `TryOnQuotaPolicy`, `ProviderResult`, `OutfitComposer`),
`core/jobs.py`, `adapters/tryon_provider.py`, `adapters/image_fetcher.py`, migration 0007,
`services/tryon_results.py`, `services/tryon_runners.py` (`TryOnJobRunner`, `ImageJobRunner`,
`SetImageJobRunner`, `TryOnSweeper`), job methods of `TryOnService`, `workers/tryon_jobs.py`
(`TryOnJobConsumer`), routes in `api/tryon.py` and `api/webhooks.py`, `eval` fakes.

## 2. Points the design leaves open
1. Quota counts jobs in flight (ADR 0012). Set jobs cost one image use (BR20).
2. A cached result is the same customer's completed job with the same photo bytes and the same variants, whose
   file still exists.
3. `Idempotency-Key` is required (a UUID). It is stored per user for 24 h, inside the per-user lock.
4. `TryOnProvider.supports_webhook`: without it the worker polls processing jobs; with it, only stale ones.
5. `Notifier.subscribe` yields `{}` once subscribed and while idle, so the SSE handler subscribes before it reads
   the job and re-reads it even if a message is lost. A stream closes after 11 minutes at the latest.
6. A webhook for an unknown or finished job is acknowledged and ignored (idempotent by `provider_ref`).
7. If the photo was deleted while the job ran, the job completes without storing the result.
8. No real provider yet (D2): without one, creating a job answers `FEATURE_DISABLED`. `ProviderFactory` and the
   real adapter are M9.
9. A crash between submitting and saving `provider_ref` resubmits on redelivery (one extra provider call).

## 3. Tests
B9 F1, F3, F4; JB-01 quota policy and composer; JB-02 create rules and errors; JB-03 cache costs no quota;
JB-04 idempotency; JB-05 concurrent creates respect the limit; JB-06 runners (image, set shared photo, composed);
JB-07 webhook idempotent, bad signature; JB-08 failure refunds quota; JB-09 sweeper (timeout, last fetch, polling);
JB-10 SSE stream; JB-11 history, delete photo removes results; JB-12 worker end to end.
