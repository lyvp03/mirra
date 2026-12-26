# Deploying Mirra (owner's runbook)

One VPS runs the ten containers of B3 5-2 behind Caddy (B3 5-1). The images come from GHCR, built
by the `images` job of `.github/workflows/ci.yml`. This folder holds everything the server needs:

| File | What |
| --- | --- |
| `compose.prod.yml` | the production stack; only Caddy publishes ports (80, 443, 443/udp) |
| `Caddyfile` | TLS for `DOMAIN` and `media.DOMAIN`, routes, headers, CSP |
| `env/*.env.example` | every setting, secrets marked `[secret]`; the real files live on the server only |
| `deploy.sh` | first deploy, later deploys, demo bundle (ADR 0047), restore of a pre-deploy dump, MinIO users, status |
| `smoke.sh` | read-only checks through Caddy (TLS, home, catalog, JWKS, ai, media, `/internal`) |

Plan: `docs/plans/c11-release.md` sections 2-5. Rows of `docs/plans/owner-todo.md` are named
where they fit below.

## 1. Before the server

1. **Images** (rows 11, 12). Push to `main` (or a tag): the `images` job builds `mirra-core`,
   `mirra-ai`, `mirra-web` and pushes `ghcr.io/<owner>/mirra-*:sha-<12>` and `:main`. In GitHub,
   Packages, make the three packages public (plan section 9 item 4), or log the server in with
   a read-only token (`docker login ghcr.io`).
2. **MinIO image** (ADR 0035): copy the value of `MINIO_IMAGE` at the top of `ci.yml` into
   `MINIO_IMAGE` of infra.env, so the server runs the image CI tested.
3. **Accounts and keys** (rows 1-4, 10, 14): payOS, SMTP (Gmail with an App Password, or Brevo or
   Resend with SPF and DKIM records on the domain), production OpenAI and Gemini keys with a spend limit, Langfuse; the webcam's Modal app
   (ADR 0040) deployed, with its address and service key. FASHN and iKawn only if chosen instead.
   Nothing from a dev `.env` goes to the server (row 14).

## 2. VPS and DNS (row 9)

- VPS: 2 vCPU, 4 GB RAM, 60 GB SSD or more, Ubuntu 24.04, Singapore (plan section 9 item 1).
- DNS: `A` (and `AAAA` if the VPS has IPv6) records for `DOMAIN` and `media.DOMAIN` to the VPS.
  Wait until `dig +short DOMAIN` and `dig +short media.DOMAIN` answer the VPS address: Caddy asks
  Let's Encrypt for both certificates at its first start.
- Prepare the machine (as root):

  ```sh
  apt-get update && apt-get -y upgrade
  curl -fsSL https://get.docker.com | sh          # Docker Engine and the compose plugin
  adduser --disabled-password mirra && usermod -aG docker mirra
  # SSH keys only; firewall: SSH, 80/tcp, 443/tcp, 443/udp
  ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw allow 443/udp && ufw enable
  mkdir -p /srv/mirra/{deploy,env,keys,initdb,seed,backups,state}
  chown -R mirra:mirra /srv/mirra && chmod 700 /srv/mirra/env /srv/mirra/backups
  ```

  Docker publishes ports past `ufw`; that is fine here because only Caddy publishes any.
- Free uptime check (plan section 9 item 6): e.g. UptimeRobot on `https://DOMAIN/` and
  `https://DOMAIN/api/v1/categories`.

## 3. Files on the server

From a checkout of the commit you deploy (on your machine):

```sh
scp deploy/compose.prod.yml deploy/Caddyfile deploy/deploy.sh deploy/smoke.sh \
    scripts/minio_users.py  mirra@VPS:/srv/mirra/deploy/
scp docker/postgres/init-ai.sh   mirra@VPS:/srv/mirra/initdb/10-init-ai.sh
scp docker/postgres/init-core.sh mirra@VPS:/srv/mirra/initdb/20-init-core.sh
scp docker/postgres/init-backup.sh mirra@VPS:/srv/mirra/initdb/30-init-backup.sh
# the backup role's bootstrap script, once it exists (plan section 6): 30-init-backup.sh
scp ai_service/data/seed/mirra-data.zip mirra@VPS:/srv/mirra/seed/
```

Thesis demo server only (ADR 0047): the photos, FAQ edits, support contacts and demo orders of the dev
shop. Export the bundle from a checkout with the dev stack running, then copy it and its script:

```sh
uv run --project core_api python scripts/demo_bundle.py export ../mirra-export/ec2-demo
scp scripts/demo_bundle.py mirra@VPS:/srv/mirra/deploy/
scp -r ../mirra-export/ec2-demo mirra@VPS:/srv/mirra/seed/demo
```

`deploy.sh first` loads it when `/srv/mirra/seed/demo` is there; on a server that is already up,
`./deploy.sh demo`. Run that again shortly before a demo: it adds demo orders from the last run until
now, so the dashboard's recent days are not empty (ADR 0052). Leave the folder out for a shop that takes real orders.

On the server: `chmod +x /srv/mirra/deploy/*.sh`.

The bootstrap scripts run only when the `pg_data` volume is empty (first start of Postgres). They
also create an unused `mirra_test` database; it is harmless.

**Env files.** Copy `deploy/env/*.env.example` to `/srv/mirra/env/infra.env`, `core.env`,
`ai.env`, fill them, then `chmod 600 /srv/mirra/env/*.env`. Every `[secret]` is a fresh value:

```sh
openssl rand -hex 32   # passwords and service keys
openssl rand -hex 20   # MinIO secret keys (8-40 characters)
```

What goes where (B3 5-4; plan section 4):

| File | Values | Owner-todo |
| --- | --- | --- |
| `infra.env` | `GHCR_OWNER`, `MIRRA_TAG`, `MINIO_IMAGE`, `DOMAIN`, `ACME_EMAIL`, `ACME_CA`, `CSP_HEADER`; Postgres superuser, `mirra_core`, `mirra_ai`, `mirra_backup` passwords; the two service keys; MinIO root and the per-service MinIO keys | 9, 12, 14 |
| `core.env` | first Admin, payOS, SMTP, backup store (`BACKUP_S3_*`), limits | 1, 8, 10, plan 9 item 7 |
| `ai.env` | OpenAI, Gemini, Langfuse keys; the webcam's Modal address and key (`SELFHOST_TRYON_*`); FASHN or iKawn keys only if chosen instead; `CHAT_STAFF_ENABLED=true` | 2, 3, 4 |

Values shared by two containers (database passwords, service keys, MinIO keys) are written once,
in `infra.env`; `compose.prod.yml` hands each container only its own, under the name that service
reads. Topology (internal URLs, `ENV=prod`, `PUBLIC_WEB_URL`, `MINIO_PUBLIC_ENDPOINT`, JWKS) is set
by `compose.prod.yml` and derived from `DOMAIN`.

**JWT signing key** (row 14): a new pair made for the server, never the dev pair.

```sh
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out /srv/mirra/keys/private.pem
sudo chown 10001 /srv/mirra/keys/private.pem && sudo chmod 400 /srv/mirra/keys/private.pem
```

(uid 10001 is the `mirra` user inside the core image; keep `/srv/mirra/keys` itself at mode 755 so
that user can reach the file through the bind mount.)

## 4. First deploy (staging first)

Staging and production are the same server before launch (plan section 9 item 1). For the first
runs set `ACME_CA` to Let's Encrypt staging and `CSP_HEADER=Content-Security-Policy-Report-Only`.

```sh
cd /srv/mirra/deploy
./deploy.sh first <commit sha>     # or leave the sha out to use MIRRA_TAG from infra.env
```

It runs, in order: pull; Postgres, Redis, MinIO, Jaeger; MinIO users (`minio_users.py`: core
reads and writes `products`, ai reads and writes `tryon` and reads `products`); core and ai
migrations; seed (catalog, settings, provinces); first Admin from `ADMIN_EMAIL` and
`ADMIN_PASSWORD` (row 8); the demo bundle when `/srv/mirra/seed/demo` is there (ADR 0047); core, ai, web, Caddy in that order with health waits; ai reindex;
`tryon.terms_version` (row 7b, `TRYON_TERMS_VERSION`, default `2026-12`; row 7 for the text);
payOS `confirm-webhook` for `https://DOMAIN/api/v1/payments/payos/webhook` (row 1); `smoke.sh`.
Running it again is safe: every step adds only what is missing.

Then by hand:

1. One VietQR order of 1,000 VND paid end to end; the order turns paid (row 1).
2. One photo try-on (`TRYON_PROVIDER`) and one webcam session (`REALTIME_PROVIDER`) from a phone.
3. Remove `ADMIN_PASSWORD` from `core.env`.
4. Load tests and the staging Playwright run (plan section 8), the NFR table.
5. Browser console on the main pages: no CSP report. Then go live (plan section 10): set
   `ACME_CA` to production, `CSP_HEADER=Content-Security-Policy`, wipe and re-seed if the staging
   data must go, and `./deploy.sh <same sha>` (restarts Caddy with the new settings).

Jaeger UI: `./deploy.sh jaeger` prints the SSH tunnel command (the UI is never published).

## 5. Later deploys

```sh
cd /srv/mirra/deploy && ./deploy.sh <commit sha>
```

Copy `compose.prod.yml`, `Caddyfile` and the scripts again first when the commit changed them.
Order (B3 5-3; plan section 5): pull the new images; `pg_dump` of schemas `core` and `ai` to
`/srv/mirra/backups/predeploy-<time>-<old>-to-<new>.dump` (the newest 10 are kept); migrate core;
restart core-api and core-worker, wait until healthy; migrate ai; restart ai-service and
ai-worker; restart web; reload Caddy; `smoke.sh`. `MIRRA_TAG` in `infra.env` is updated only when
every step passed; `./deploy.sh status` shows it and the previous tag.

## 6. Rollback

- **Code only** (migrations are compatible, or none ran): `./deploy.sh <previous sha>` (printed by
  `./deploy.sh status` and by a failed deploy).
- **A migration that cannot be undone**: `./deploy.sh restore /srv/mirra/backups/predeploy-...dump`
  (stops the applications, restores schemas `core` and `ai`; writes made after the dump are lost),
  then `./deploy.sh <previous sha>`.
- MinIO objects are not part of the dump; product photos are re-created by the seed, try-on photos
  are deleted after 30 days anyway (BR16).

Nightly backups off the server and the restore drill: plan section 6 (`BackupJob`,
`scripts/restore_drill.py`).
