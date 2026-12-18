# ADR 0035: The MinIO server comes from the pgsty fork

- Status: accepted (owner's choice, 2026-12-18).
- Context: B3 5-2 names the image `minio/minio`. MinIO archived its repository and its images are gone: Docker Hub
  since 2026-11-30, `quay.io/minio/minio` since (no such manifest), and `dl.min.io` answers 410 for the binaries.
  CI could not start MinIO, so no integration or contract test ran there, and a new machine could not run
  `docker compose up`. Plans C2 and C11 call this decision "ADR 0031", a number that was then used for the OpenAPI
  documents.

## Decision

Development, CI and production use the community fork `pgsty/minio`, one release pinned by tag and digest:

`pgsty/minio:RELEASE.2026-08-04T00-00-00Z@sha256:b6bfe7239bfc83fb90d31612d9704d86039dd714f7904b3f1ad68f211e602372`

It stands in `docker-compose.yml` and at the top of `.github/workflows/ci.yml`, which change together; the server's
`infra.env` takes the value of `ci.yml`.

## Checked before the change (2026-12-18)

- The storage, backup, image, seed and try-on integration tests of both services: 31 and 54 passed against it.
- `scripts/minio_users.py` (buckets, policies, users) runs against it, and `mc ready local`, the health check of
  both compose files, works inside the image.
- It reads a copy of the development volume written by `RELEASE.2025-09-07T16-13-09Z`: all 1041 objects are
  listed, and the two pictures compared are served byte for byte.

## Alternatives rejected

- The old official image, mirrored from this machine into GHCR (the plan's recommendation): the same bytes as
  before, but no fixes will ever come, and the owner has to log in and push it by hand.
- Another S3 store (SeaweedFS, Garage): no bucket policies as `minio_users.py` uses them.

## Consequences

- We trust a third party's build. The digest keeps it from changing under us; updates are deliberate.
- Going back to an older MinIO on a volume the new release has written is not tested.
- The next `docker compose up -d` on a development machine replaces the MinIO container; its data volume stays.
