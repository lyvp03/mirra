# Plan: trace viewer and usage summary, UC26/UC28 (roadmap M12, rev 1, 2026-11-29)

Design: B6 `4-5`; B5 `1-3`, `2-5`, `4-1`, `4-3`, `6-4`; B2 `UC28`. Deviation: ADR 0013 (no tool count).

## 1. Files
`domain/observability.py`, `schemas/observability.py`, `services/trace.py` (`TraceService`),
`services/usage.py` (`UsageService`), `api/admin.py`, `api/internal.py`, `TraceStore.fetch_trace`, new repository
queries. Setting `INTERNAL_SERVICE_KEY` (core calls ai_service; one key per direction, B5 2-5).

## 2. Points the design leaves open
1. `from` and `to` are Vietnam calendar days, both included. The summary covers at most 366 days.
2. A row never carries `guest_session_id`: it is what authenticates a guest.
3. Detail fetches the newest 20 traces, 5 at a time, each within 8 s. `traces_available` is false when none came.
4. Success rate = completed / (completed + failed); null when neither.
5. Webcam seconds and job counts are those started in the period. Costs are in USD.
6. Without `INTERNAL_SERVICE_KEY` every internal call is refused.

## 3. Tests
OB-01 list filters and aggregates; OB-02 detail with and without traces; OB-03 admin only; OB-04 usage summary and
budget warning; OB-05 service key; OB-06 Langfuse observation mapping.
