# Plan: release (roadmap C11; rev 1, 2026-12-05)

Design: B3 `5-1`…`5-6`, `6`; B6 `3-5` (BackupJob, BackupTarget), `4-5` (NFR13); B9 `non-functional-testing`,
`environment-data-and-exit-criteria`, `test-strategy-and-levels`; B1 `6-2`; B7 `6-3`, `7-7` (NFR03). ADRs 0008, 0009,
0014, 0018, 0023, 0026, 0029, 0030. Owner rows: `owner-todo.md` 7, 7b, 8–17.

Owner decisions: section 9. The MinIO image (ADR 0031) needs the owner's choice; the rest is prepared by the assistant
and run by the owner where it needs accounts, money or a server. Steps are marked [A] (assistant alone), [O] (owner),
[A→O] (assistant prepares, owner runs).

## 1. What exists and what is missing

| Area | Exists | Missing |
| --- | --- | --- |
| Images | Multi-stage Dockerfiles for core, web, ai; non-root; HEALTHCHECK | No registry or tags; core and web images never built here (row 11); no `pg_dump` 17 in the core image |
| Compose | Profile `app` with the ten containers of B3 5-2 | Dev fallbacks everywhere, no log rotation, no `caddy_data`, no `mirra_backup` role, MinIO root keys for both services |
| Caddy | `:80`, `/ai`, `/api`, `/internal` 404 | TLS, media host, headers, CSP (ADR 0023), body limits |
| CI | ai, core, web jobs | Red since 2026-11-30 (MinIO image, row 12); core job without `--cov`; no contract job, no image build, no caches |
| Backups | none | BackupJob, S3BackupTarget, role, restore drill (B3 5-6) |
| Monitoring | Jaeger in memory, Langfuse Cloud | external uptime check, Jaeger memory cap |
| Quality | coverage settings (`fail_under=70`), ai 97 %, contract run, schemathesis on ai, `ai_service/load/chat.js` | core coverage measured fresh, k6 scenarios, TTFT probe, staging Playwright, the NFR table; NFR03 failing in the eval (tool turns p95 ≈ 5.4 s) |

## 2. Production compose and TLS (B3 5-1, 5-2, 5-5)

- A standalone `deploy/compose.prod.yml`: images `ghcr.io/<owner>/mirra-{core,ai,web}:${MIRRA_TAG:?}`, no `build:`,
  `${VAR:?}` for every secret, only Caddy publishes 80/443/443-udp, `restart: unless-stopped`, json-file logs 10m×3,
  env files `/srv/mirra/env/{core,ai,infra}.env`, Jaeger `MEMORY_MAX_TRACES=10000`, keys mounted read-only.
- `deploy/Caddyfile`: `{$DOMAIN}` with the dev routes, `flush_interval -1` for SSE, `request_body max_size 25MB`,
  `/internal/*` 404, compression only for the web; `media.{$DOMAIN}` → MinIO, GET/HEAD only, console not exposed;
  Caddy aliased `media.$DOMAIN` on `edge`; headers: HSTS, nosniff, Referrer-Policy, Permissions-Policy `camera=(self)`,
  CSP allowing `media.$DOMAIN` and Decart's `api`, `lk`, `*.lkc` hosts over https and wss, report-only on staging first.
- Code changes: ai `MINIO_PUBLIC_SECURE`; `CHAT_STAFF_ENABLED=true` in production; both services refuse `ENV=prod` with
  any known dev secret.

## 3. Images and registry

- GHCR `mirra-core`, `mirra-ai`, `mirra-web`, tags `sha-<12>` and `main`; `docker/build-push-action`, amd64, gha cache.
- Core image gains `postgresql-client-17` (PGDG) for the backup.
- MinIO image (ADR 0031, owner): (a) `quay.io/minio/minio` pinned by digest; (b) the same mirrored into GHCR with a
  pinned tag (falling back to the image cached on this machine); (c) built from source in CI; (d) `bitnami` legacy;
  (e) another store (SeaweedFS, Garage — no bucket policies). Recommendation: (b).

## 4. Secrets and configuration (B3 5-4; row 14)

Files in `/srv/mirra/env/` (mode 600), documented by `deploy/env/*.example`. infra.env: DB and MinIO root passwords,
backup role, `DOMAIN`, `ACME_EMAIL`, `MIRRA_TAG`. core.env: `ENV=prod`, URLs, `MINIO_PUBLIC_ENDPOINT=media.$DOMAIN`,
`MINIO_PUBLIC_SECURE=true`, JWT key path, `AI_SERVICE_URL`, payOS, SMTP, OTel, per-bucket MinIO keys,
`INTERNAL_SERVICE_KEY`, `AI_SERVICE_KEY`, `BACKUP_*`. ai.env: `ENV=prod`, JWKS from core, `PUBLIC_BASE_URL`, Langfuse,
`TRYON_PROVIDER=fashn`, `REALTIME_PROVIDER=decart`, `CHAT_STAFF_ENABLED=true`, LLM, FASHN, Decart and MinIO keys. A new
JWT pair on the server; production LLM keys with spend limits; per-bucket MinIO users via `scripts/minio_users.py`.

## 5. Deploy steps (B3 5-3)

First deploy [A→O]: VPS and DNS; copy `deploy/` and env files; pull; start postgres, redis, minio, jaeger; migrate core
then ai; seed (copy `mirra-data.zip`); create-admin; start core → ai → web + caddy; reindex; set-setting terms; payOS
confirm-webhook and the 1,000 ₫ check; FASHN/Decart keys and one manual try-on and webcam session; `deploy/smoke.sh`.
Later deploys `deploy.sh <sha>`: dump first, migrate core, restart core, migrate ai, restart ai, restart web.
Rollback: previous sha; restore the pre-deploy dump if a migration cannot be undone.

## 6. Backups (B3 5-6, B6 3-5)

`core_api/workers/backup.py`: `BackupJob`, `BackupTarget`, `S3BackupTarget`; `pg_dump -Fc -n core -n ai` as
`mirra_backup`; mirror `products` (never `tryon`, BR16); keep 7; cron 02:00 Asia/Ho_Chi_Minh, off without
`BACKUP_S3_ENDPOINT`; a `backup` command. `scripts/restore_drill.py` restores into `mirra_restore` and a
`products-restore` bucket and compares counts; result recorded in `docs/eval/`.

## 7. CI repair

MinIO from the ADR 0031 image; core coverage gate; a `contract` job running `scripts/contract_core.py`; Playwright and
`.next` caches; an `images` job (push on `main` or tags); concurrency group and timeouts.

## 8. Quality gates (B9)

Coverage ≥ 70 % of domain + services in both services (core measured fresh); contract run plus schemathesis on public
routes; k6 under `load/`: browse (50 VU), search (20 VU), cart + COD checkout (15 VU, no oversell), chat with a TTFT
probe (NFR03 < 3 s), try-on jobs; staging Playwright (`web/playwright.staging.config.ts`, `web/e2e-staging/`); the NFR
table in `docs/eval/<date>-nfr-staging.md`. Parked: ai `IdempotencyStore` get/save with scope (B6 2).

## 9. Decisions for the owner

1. VPS: 2 vCPU, 4 GB RAM, ≥ 60 GB SSD, Singapore (about 20–25 USD a month), also used as staging before launch.
2. Domain with A records for the apex and `media.`.
3. SMTP: Brevo or Resend with SPF/DKIM.
4. Registry: GHCR, public packages.
5. MinIO image: option (b) (ADR 0031).
6. Monitoring: as designed plus a free uptime check.
7. Backup store: Cloudflare R2 or Backblaze B2.
8. NFR03: apply the latency options after the staging measurement if it still fails.
9. B5 OpenAPI YAML: drop formally; export both generated documents for the thesis.
10. A fake try-on provider allowed in production settings for the staging load run (code + ADR), or cut that scenario.
11. Cut order if short: deploy job, per-bucket MinIO keys, try-on k6, Jaeger in production, automatic backup (manual
    command + host cron). Never cut: TLS, secret rotation, green CI, the coverage gate, one restore drill.

## 10. Order of work

[A] plan and ADR 0031 draft → [O] choose the MinIO image → [A] CI repair → [A] core coverage ≥ 70 % → [A] ai
IdempotencyStore → [A] production guards, ai `MINIO_PUBLIC_SECURE` → [A] backup and restore drill → [A] contract and
image CI jobs → [A] deploy files (validated locally with `DOMAIN=localhost`) → [A] k6 and staging Playwright (dry-run
locally) → [O] VPS, domain, SMTP, backup store, production keys, payOS, FASHN, Decart, secret rotation → [A→O] first
deploy as staging, k6, Playwright, NFR table → [O] NFR03 decision → [A→O] enforce CSP, wipe, re-seed, go live → [A→O]
restore drill → [A] record C11.

## 10b. Progress

2026-12-05: every [A] step done and pushed; the rest waits for the owner.

- Coverage: core_api domain + services 98.24 % (3808 statements), ai_service 97 %; the CI core job now enforces 70 %.
- Production guards in both services (dev secrets refused under `ENV=prod`); empty non-text settings fall back to
  their defaults; ai `MINIO_PUBLIC_SECURE`; ai `IdempotencyStore.get/save` with a scope (B6 2). core 1821 tests, ai
  1134.
- Backups: `BackupJob` (pg_dump of core and ai as `mirra_backup`, products mirror, keep 7, 02:00), `core-worker backup`,
  pg_dump 17 in the core image, the role's init script in dev, CI and production; restore drill PASS
  (`docs/eval/2026-12-05-restore-drill.md`).
- Deploy: `deploy/compose.prod.yml`, `deploy/Caddyfile` (TLS, headers, report-only CSP), env examples, `deploy.sh`,
  `smoke.sh`, runbook, `scripts/minio_users.py`; validated with `compose config`, `caddy validate`, shellcheck and
  actionlint. Not run: no server yet.
- CI: concurrency, timeouts, core coverage gate, contract job, caches, images job (pushes from `main` or tags — the
  repository has no `main` yet). The MinIO image is `quay.io/minio/minio:latest` provisionally, waiting for ADR 0031.
- Load: k6 browse, search, cart + checkout, try-on, chat; `scripts/ttft_probe.py`; staging Playwright. Dry runs at
  2 VU locally: 0 % errors; local latencies vary with the machine's load and are not the NFR measurement.
- Waiting for the owner: ADR 0031 (MinIO image), a `main` branch or release tags, VPS, domain, SMTP, backup store,
  production keys, payOS, FASHN, Decart, secret rotation, the staging run (k6, Playwright, NFR table), the NFR03
  decision, enforcing the CSP, go-live and the drill on the server (owner-todo rows 1–17).
