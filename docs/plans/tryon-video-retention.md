# Plan: photo retention and try-on video, UC30 and UC13 (roadmap M9, 2026-11-29)

Design: B6 `4-2` (`RetentionService`, `VideoJobRunner`); B1 `UC30`, `UC13`; B4 `8-2`; B5 `4-1`, `7-2`.

## Done
- `RetentionService.purge_expired`: photos and result files older than `photo.retention_days`, daily at 04:00
  Vietnam time and on demand (`python -m ai_service.workers purge`). It needs MinIO only. A file that cannot be
  deleted is logged and retried the next day.
- `POST /tryon/jobs/{id}/video` and `VideoJobRunner`: from the customer's own finished picture, separate daily
  quota, `Idempotency-Key`, budget gate. A video lists the items of its picture.

## Points the design leaves open
- A video of a job that is unfinished, deleted or itself a video answers `TRYON_NOT_AVAILABLE`.
- A video result is accepted when it is an MP4 container.
- Deleting a photo also removes its videos; a video that finishes after its picture was deleted stores nothing.

## Not done (blocked on D2, roadmap track P)
- A real `TryOnProvider` adapter and `ProviderFactory` (B6 6-1), and one live check through a tunnel. Until then
  the job routes work only in the dev app and dev worker, with the fake provider.
