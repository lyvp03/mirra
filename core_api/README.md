# core_api

The shop service of Mirra (FastAPI, Python 3.12): accounts, catalog, cart, orders, payments,
inventory and administration. Design: `docs/design/` (read-only); plans in `docs/plans/`
(`core-api-roadmap.md`); decisions that differ from the design in `docs/adr/`.

## First setup

```bash
# from the repo root
docker compose up -d
cp core_api/.env.example core_api/.env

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

API documents (`ENV=dev`): <http://127.0.0.1:8000/api/v1/docs>.

## Checks

```bash
uv run ruff check --fix && uv run ruff format
uv run lint-imports
uv run pytest -x                      # everything; needs docker compose up -d
uv run pytest -m "not integration"    # unit tests only
```

Integration tests use the database `mirra_test` and Redis database 14, never the dev data.
