# ADR 0012: the daily try-on quota counts jobs in flight

- Status: accepted (2026-11-29, owner's decision)
- Context: B4 `tryon-jobs`, B6 `4-2` (`count_completed_today`), B1 UC12.3

## Context

B4 stores no "used" counter: the quota is the number of `COMPLETED` jobs of the day, and a `FAILED` job gives the
use back because it is never counted. Jobs run asynchronously, so a customer can create any number of jobs before
the first one completes. All pass the check, all are sent to the paid provider, and the limit of 5 images per day
is exceeded.

## Decision

The used count is the day's jobs in `PENDING`, `PROCESSING` or `COMPLETED`. `FAILED` jobs are not counted, so the
refund still happens by itself. The count and the insert run under a per-user advisory lock. The repository method
keeps its B6 name, `count_completed_today`.

## Consequences

- The limit cannot be exceeded by creating jobs quickly.
- A job stuck in flight holds one use until it completes or the sweeper fails it after 10 minutes.
