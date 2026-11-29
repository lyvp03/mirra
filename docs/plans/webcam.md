# Plan: webcam try-on, UC33 (roadmap M10, rev 1, 2026-11-29)

Run under the owner's go-ahead for the whole roadmap. Design: B6 `4-3`, `5-5`; B5 `4-1`, `5-4`, `7-1`, `7-2`;
B4 `webcam-sessions`; B1 `UC33`; B2 `UC33`.

## 1. Files
`domain/webcam.py` (`WebcamBudgetPolicy`, `WebcamLimits`), `adapters/realtime_tryon.py`
(`RealtimeTryOnProvider`), migration 0008, `models/webcam.py`, `repositories/webcam.py`
(`WebcamSessionRepository`), `schemas/webcam.py`, `services/webcam.py` (`WebcamService`),
`workers/webcam_sweep.py` (`WebcamSweepJob`), `api/webcam.py`, fake provider in `eval`.

## 2. Points the design leaves open
1. **Daily limit.** B4 counts sessions by `started_at`; UC33 5a/5b say a refused camera or a failed connection
   does not use the session. A session closed with `used_seconds = 0` is therefore not counted.
2. `used_seconds` is the provider's figure when the adapter can get it, else the browser's, clamped to
   `0..max_seconds` (B5 5-4). **Risk:** without a provider figure, a modified client can report 0, keeping the
   budget and the daily session. B1 6-1 already asks for a server-side cut-off or a low budget: check this in the
   provider benchmark.
3. Sweeper grace period: 10 s after `max_seconds`.
4. A snapshot is checked for type and size and stripped of metadata; no person check.
5. No real provider yet (D2): without one the routes answer `FEATURE_DISABLED` and availability is false.

## 3. Tests
WC-01 budget policy; WC-02 availability; WC-03 open rules and set reference image; WC-04 concurrent opens never
exceed the budget; WC-05 provider failure returns the reservation, and a provider slower than the session is
stopped; WC-06 end (provider figure, clamp, not open, owner); WC-07 snapshot into history; WC-08 sweeper charges
abandoned sessions in full. Migration 0008 is covered by `test_migrations.py`.
