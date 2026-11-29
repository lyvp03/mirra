# ADR 0009: integration tests use Compose / CI services, not testcontainers

- Status: accepted (2026-11-29)
- Context: roadmap decision D5; B9 `environment-data-and-exit-criteria`, `test-code-skeleton`

## Context

B9 says integration tests run on testcontainers (Postgres 17 + pgvector, Redis, MinIO), created and removed
per test session. The tests written so far connect to services that already run: Docker Compose on the
developer machine, service containers in GitHub Actions. The database is bootstrapped by
`docker/postgres/init-ai.sh` in both places, so tests run as the limited role `mirra_ai`.

## Decision

Keep that setup.

- Integration tests read `TEST_DATABASE_URL` and `TEST_REDIS_URL`; defaults point at the Compose services.
- They use their own database (`mirra_test`) and Redis database (15), migrated to head once per session.
- Isolation comes from the fixtures: truncated tables and a unique stream name per test.

## Consequences

- No testcontainers dependency, and one database bootstrap script for dev and CI.
- The services must be started first (`docker compose up -d`).
- Tests share the database, so they cannot run in parallel without a database per worker.
- MinIO tests (roadmap M7) follow the same rule; CI then needs a MinIO service.
