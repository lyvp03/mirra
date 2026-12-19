# core_api

The shop service of Mirra (FastAPI, Python 3.12): accounts, catalog, cart, orders, payments,
inventory and administration. Design: `docs/design/` (read-only); plans in `docs/plans/`
(`core-api-roadmap.md`); decisions that differ from the design in `docs/adr/`.

## First setup

```bash
# from the repo root
docker compose up -d
cp core_api/.env.example core_api/.env
uv run --project core_api python scripts/dev_keys.py     # signing key for access tokens

# from core_api/
uv sync
uv run alembic upgrade head
```

A Postgres volume created before `core_api` existed has no `mirra_core` role yet. Create it once
(it only adds a role and grants):

```bash
docker compose exec postgres bash /docker-entrypoint-initdb.d/20-init-core.sh
```

## Run

| What | Command (from `core_api/`) |
| --- | --- |
| Service | `uv run uvicorn core_api.main:create_app --factory --reload --port 8000` |
| Worker (e-mails) | `uv run python -m core_api.workers` |
| First Admin (`ADMIN_EMAIL`, `ADMIN_PASSWORD`) | `uv run python -m core_api.workers create-admin` |
| Catalog, default settings, provinces and wards | `uv run python -m core_api.workers seed` |
| One backup now (`BACKUP_*`) | `uv run python -m core_api.workers backup` |

`seed` reads `ai_service/data/seed/mirra-data.zip` (or `--zip PATH`) and uploads the product photos to the bucket
`products`. It never changes or removes a row, so it is safe to run again: products and FAQs are loaded only into
an empty table; missing categories, size charts and settings are added. It needs Redis too: what it adds is
announced for the AI service's search index.

`seed` also loads the 34 provinces and 3,321 wards from `src/core_api/data/admin_units.csv` (or
`--admin-units PATH`), upserting them by code and never deleting one, since addresses point at them. The file, its
sources and their attribution are described in `src/core_api/data/README.md` (ADR 0022).

API documents (`ENV=dev`): <http://127.0.0.1:8000/api/v1/docs>.

Without `SMTP_HOST` (dev) every e-mail is written to `core_api/.outbox/`; open the file to
follow its link. ai_service verifies core's tokens: set its
`JWKS_URL=http://127.0.0.1:8000/api/v1/.well-known/jwks.json`.

## Backups

core-worker backs up every night at 02:00 Asia/Ho_Chi_Minh when `BACKUP_S3_ENDPOINT` is set (B3 5-6):
`pg_dump -Fc -n core -n ai` as the read-only role `mirra_backup` to `db/YYYY-MM-DD/mirra.dump`, and the bucket
`products` to `products/YYYY-MM-DD/`, on an S3-compatible store; `BACKUP_KEEP` (7) dated sets of each are kept. The
bucket `tryon` is never copied (BR16). The image carries `pg_dump` 17; on a machine without it, pass
`--pg-dump "docker compose exec -T -e PGPASSWORD postgres pg_dump"`.

A Postgres volume created before the backup has no `mirra_backup` role. Create it once:

```bash
docker compose exec -T postgres bash -s < docker/postgres/init-backup.sh
```

The restore drill (`scripts/restore_drill.py`) restores the newest set into the database `mirra_restore` and the
bucket `products-restore` and prints PASS or FAIL:

```bash
# from the repo root, with BACKUP_S3_* and RESTORE_SOURCE_URL in the environment
core_api/.venv/Scripts/python.exe -I scripts/restore_drill.py     --pg-prefix "docker compose exec -T -e PGPASSWORD postgres"
```

### Moving the dev data to another machine

Git holds the code and the seed only. Accounts, orders, chats, settings and the pictures added since live in the
Docker volumes `mirra_pg_data` and `mirra_minio_data`. From the repo root (Git Bash on Windows):

```bash
bash scripts/dev_data.sh save DIR            # old machine: DIR/mirra.dump and DIR/minio.tar
bash scripts/dev_data.sh restore DIR --yes   # new machine: replaces its data with them
```

Keep DIR private and out of git: it holds accounts and customers' photos (the bucket `tryon`, which the nightly
backup leaves out on purpose). The `.env` files are copied by hand; `.dev-keys/` is made again by
`scripts/dev_keys.py`, after which everyone signs in again. `docker compose down -v` deletes the volumes.

## Checks

```bash
uv run ruff check --fix && uv run ruff format
uv run lint-imports
uv run pytest -x                      # everything; needs docker compose up -d
uv run pytest -m "not integration"    # unit tests only
```

Integration tests use the database `mirra_test` and Redis database 14, never the dev data. The storage tests
create and remove their own buckets (`test-...`) in the local MinIO.
