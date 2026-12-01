# ai_service

Mirra AI service (FastAPI + LangGraph, Python 3.12): shopping assistant, photo and webcam try-on,
semantic search, product drafts, admin traces and AI usage. Design: `docs/design/` (read-only);
plans in `docs/plans/`; decisions that differ from the design in `docs/adr/`.

core-api serves accounts only so far (`core_api/README.md`). For development a fake core
(fixtures) stands in for its shop data, and fake providers stand in for the try-on and realtime
services, which are not chosen yet.

## First setup

```bash
# from the repo root
docker compose up -d                        # Postgres + pgvector, Redis, MinIO, Jaeger
cp ai_service/.env.example ai_service/.env  # then fill the keys you have
uv run --project ai_service python scripts/dev_keys.py       # signing key (see "Access tokens")
uv run --project ai_service python scripts/fetch_models.py   # pose model for the photo check

# from ai_service/
uv sync
uv run alembic upgrade head                 # also needed after pulling new migrations
```

An empty key turns its feature off (`FEATURE_DISABLED`); the service still starts.
`OPENAI_API_KEY` is the chat model, `GEMINI_API_KEY` the embeddings, `LANGFUSE_*` the chat traces,
`MINIO_SECRET_KEY` the photos (`mirra_minio_dev` with the compose defaults).

Uploaded photos are checked by OpenAI moderation (ADR 0014): without `OPENAI_API_KEY` uploads are
refused, unless `PHOTO_MODERATION=off` (local development only; the dev app does this by itself).

## Run

| What | Command (from `ai_service/`) |
| --- | --- |
| Service with fake core and providers | `uv run python -m ai_service.eval.dev_app` |
| Worker with fake core and providers | `uv run python -m ai_service.eval.dev_worker` |
| Service against a real core | `uv run uvicorn ai_service.main:create_app --factory --port 8001` |
| Worker against a real core | `uv run python -m ai_service.workers [run\|reindex\|cleanup\|purge]` |

- Chat test page: <http://127.0.0.1:8001/dev/chat>. API documents (`ENV=dev`):
  <http://127.0.0.1:8001/ai/v1/docs>.
- Test token (file `JWKS_URL` only): `uv run python ../scripts/dev_keys.py token --role
  CUSTOMER|STAFF|ADMIN`.
- On Windows, chat needs a selector event loop: use `dev_app`, or Docker. Plain `uvicorn` picks the
  proactor loop and chat refuses to start.

### Access tokens (`JWKS_URL`)

core-api signs the access tokens (RS256); ai_service only verifies them, with the keys it reads
from `JWKS_URL`.

| `JWKS_URL` | Accepted tokens | When |
| --- | --- | --- |
| `http://127.0.0.1:8000/api/v1/.well-known/jwks.json` (`.env.example`) | those core-api issues to real accounts | core-api runs on port 8000 |
| `file:///<repo>/.dev-keys/jwks.json` (printed by `scripts/dev_keys.py`) | those of `scripts/dev_keys.py` and of the chat test page | without core-api |

The two do not mix, although both use `.dev-keys/private.pem` by default: core-api names the key by
its thumbprint, the dev file by `dev-...`, so tokens of one kind are refused (`UNAUTHENTICATED`)
under the other setting. Restart ai_service after changing `JWKS_URL`. With the core-api URL, as
long as no keys have been loaded and core-api is down, requests with a token fail with
`AUTH_UNAVAILABLE`.

### In containers

```bash
# from the repo root
docker compose --profile app up -d --build
```

This builds `mirra/ai:dev`, migrates the database, then starts `ai-service` (port 8001),
`ai-worker` and Caddy, which serves `/ai` on <http://127.0.0.1:8080> without buffering server-sent
events (`docker/caddy/Caddyfile`). Both read `ai_service/.env` for secrets; compose sets the addresses. They run the real
application, so without `CORE_API_BASE_URL` chat and jobs are off and the worker exits.
In containers `JWKS_URL` is compose's `AI_JWKS_URL` (shell or root `.env`), by default the dev key
file; for tokens of the core-api container set
`AI_JWKS_URL=http://core-api:8000/api/v1/.well-known/jwks.json`.

## Checks

```bash
uv run ruff check --fix && uv run ruff format
uv run lint-imports
uv run pytest -x                      # everything; needs docker compose up -d
uv run pytest -m "not integration"    # unit tests only
uv run pytest --cov                   # coverage of domain and services, at least 70 %
```

Integration tests use the database `mirra_test` and Redis database 15, never the dev data. Tests
never call a real model.

`tests/integration/test_contract.py` sends generated requests to every endpoint. For a longer,
random run: `CONTRACT_EXAMPLES=500 uv run pytest tests/integration/test_contract.py`.

## Agent evaluation (calls real models, costs money)

```bash
uv run python -m ai_service.eval.agent_eval --split dev          # --limit 5 for a short check
```

Cases: `tests/eval/cases.jsonl`. Reports: `docs/eval/`.

## Load test (calls real models, costs money)

k6 chat scenario (`load/chat.js`). Start the service with `RATE_LIMIT_PER_MINUTE=0` and
`CHAT_GUEST_SESSIONS_PER_IP_HOUR` at least the number of virtual users, then:

```bash
# short check: 6 turns
docker run --rm -i -e BASE_URL=http://host.docker.internal:8001 \
  -e VUS=2 -e ITERATIONS=6 grafana/k6:1.3.0 run - < load/chat.js
# B9 scenario: 10 virtual users, 2 minutes (a few hundred model calls)
docker run --rm -i -e BASE_URL=http://host.docker.internal:8001 grafana/k6:1.3.0 run - < load/chat.js
```

## Observability

- Chat turns: Langfuse (`LANGFUSE_*`). Admins read them through `/ai/v1/admin/conversations`.
- Requests and jobs: set `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4317` and open Jaeger at
  <http://127.0.0.1:16686>.
- AI cost: `GET /internal/v1/usage/summary?from=&to=` with `X-Service-Key: $INTERNAL_SERVICE_KEY`.
  Set `AI_TOKEN_PRICES` / `AI_UNIT_PRICES` for every provider: a record without a price has no cost
  and does not count toward the monthly cap.
- Known limit: `cost_usd` has 4 decimals (B4, kept on purpose), so a call under USD 0.00005 (most
  guardrail and embedding calls) is stored as 0. Totals are lower than the providers' invoices;
  compare them with the provider dashboards.
