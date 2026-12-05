# Load tests (B9 non-functional testing)

k6 scenarios for the load targets of B9 ("Kiểm thử phi chức năng") and the release plan
(`docs/plans/c11-release.md` section 8). They are meant for **staging** (the production compose on
the VPS, before go-live), with fake payOS and the fake try-on provider. The figures go into
`docs/eval/<date>-nfr-staging.md`.

| Script | B9 target | What one iteration does | Thresholds |
| --- | --- | --- | --- |
| `browse.js` | ramp to 50 VUs | a page of `GET /products`, then `GET /products/{slug}`; the web pages `/products` and `/products/{slug}` too (`PAGES=false` skips them) | reads p95 < 500 ms; pages p95 < 1 s (assumed, not in the NFR table) |
| `search.js` | 20 VUs | one `q` search (accented and not), one filtered list (category, colour, size, price, stock, sale, try-on, sort, page) | reads p95 < 500 ms |
| `cart_checkout.js` | 15 VUs | a guest's cart: product read, quote without and with the ward, `POST /orders` COD with an `Idempotency-Key`; every 10th order replayed with the same key | writes p95 < 1 s; no `OUT_OF_STOCK`; no variant of the pool sold out |
| `tryon_jobs.js` | 10 jobs/min | `POST /tryon/jobs` (fake provider), then `GET /tryon/jobs/{id}` until it ends | writes p95 < 1 s, reads p95 < 500 ms, failed jobs < 1 % |
| `chat.js` | 10 VUs | a guest chat turn over SSE (runs `ai_service/load/chat.js`) | turn p95 < 15 s, errors < 1 % |
| `../scripts/ttft_probe.py` | NFR03 | N chat turns, time to the first `token` event | p95 < 3 s |

Every script also fails on an error rate ≥ 1 % (`http_req_failed`) and checks below 99 %. The
summary lists the p95 of every endpoint (`http_req_duration{kind:…,name:…}`) against its bound;
setup requests are tagged `kind:setup` and never count towards them.

## Running

From the repo root, with [k6](https://grafana.com/docs/k6/latest/set-up/install-k6/) installed:

```sh
k6 run -e BASE_URL=https://staging.example load/browse.js
```

or with Docker (the scripts import `lib/` and `ai_service/load/`, so mount the whole repo):

```sh
# Git Bash
MSYS_NO_PATHCONV=1 docker run --rm -i -v "$(pwd -W):/work" -w /work \
  -e BASE_URL=https://staging.example grafana/k6:1.3.0 run load/browse.js
# PowerShell
docker run --rm -i -v "${PWD}:/work" -w /work -e BASE_URL=https://staging.example grafana/k6:1.3.0 run load/browse.js
# Linux / macOS
docker run --rm -i -v "$PWD:/work" -w /work -e BASE_URL=https://staging.example grafana/k6:1.3.0 run load/browse.js
```

Add `--summary-export load/results/<script>-<date>.json` to keep the figures (`load/results/` is
ignored by git).

**Where to run from:** a machine other than the server (a laptop or a second small VPS). k6 on
the VPS itself takes the CPU it is measuring. Note the client's location and link in the NFR
table: from Viet Nam to a Singapore VPS adds 30–50 ms to every request.

### Addresses

| Variable | Default | Use |
| --- | --- | --- |
| `BASE_URL` | `http://127.0.0.1:8080` | the origin Caddy serves (staging: `https://<domain>`) |
| `CORE_URL` | `$BASE_URL/api/v1` | core-api, when it is not behind the same origin |
| `AI_URL` | `$BASE_URL/ai/v1` | ai-service, likewise |
| `WEB_URL` | `$BASE_URL` | the web's pages (`browse.js`) |

Local dev stack from Docker: `-e CORE_URL=http://host.docker.internal:8000/api/v1
-e WEB_URL=http://host.docker.internal:3000`.

### Load shape

By default each script runs its B9 shape. For a short check:

- `-e VUS=2 -e DURATION=15s`: constant VUs for a duration;
- `-e VUS=1 -e ITERATIONS=2`: a fixed number of iterations.

Other knobs: `TARGET_VUS` (the B9 figure), `RAMP` and `HOLD` (`browse.js`: `1m` up, `3m` held),
`DURATION` (`search.js`, `cart_checkout.js`: `3m`; `tryon_jobs.js`: `10m`), `THINK_SECONDS` (1),
`READ_P95_MS`, `WRITE_P95_MS`, `PAGE_P95_MS`, `ERROR_RATE`.

## Before a staging run

All VUs come from one address, so the per-IP limits must be raised **for the run only** (env of
the services, then restart them), and put back afterwards:

| Service | Variable | Default | For the run |
| --- | --- | --- | --- |
| core | `RATE_LIMIT_PER_MINUTE` | 300 | `0` (off) — browse alone sends about 1,500 requests a minute at 50 VUs |
| core | `AUTH_RATE_LIMIT_PER_MINUTE` | 20 | `0` — a guest's `POST /orders` runs under the sign-in limit (D11), 15 VUs place about 200 orders a minute |
| ai | `RATE_LIMIT_PER_MINUTE` | 120 | `0` — chat and try-on polling |
| ai | `CHAT_GUEST_SESSIONS_PER_IP_HOUR` | 10 | at least the chat VUs, plus turns / 20 for the probe |

Also:

- **E-mail:** each guest order mails a confirmation to `loadtest+<n>@example.com`
  (`GUEST_EMAIL_DOMAIN`). During the run leave `SMTP_HOST` empty on staging (mails go to the
  outbox folder of core-worker) or point it at a mail sink, so the real SMTP account is not
  burned on thousands of bounces.
- **Orders and stock:** `cart_checkout.js` places real COD orders and takes real stock (at most
  `THRESHOLD` units of a variant per run, never its last one). Staging is wiped and re-seeded
  before go-live (plan section 10); never run it against production.
- **Try-on:** the ai service must run `TRYON_PROVIDER=fake` (owner decision 10 of the plan: a fake
  provider allowed in the staging settings, or this scenario is cut). `tryon_jobs.js` needs a
  verified Customer (`CUSTOMER_TOKEN`, or `CUSTOMER_EMAIL` + `CUSTOMER_PASSWORD`) and a photo
  (`PHOTO_ID` of a saved photo, or `PHOTO_FILE`, a full-body JPEG/PNG path relative to `load/`).
  It accepts the photo terms for that account. Raise the setting `tryon.daily_image_quota` (Admin →
  Settings) to at least `RATE × minutes` (100 for the default 10 minutes) and put it back to 5
  afterwards. An access token lasts 15 minutes: keep `DURATION` under that with `CUSTOMER_TOKEN`.
- **Chat costs money:** every turn of `chat.js` and of the TTFT probe calls the real model. Try
  `-e VUS=1 -e ITERATIONS=1` first; the full run is 10 VUs for 2 minutes with a 5 s pause, about
  200 turns.

## The first token (NFR03)

k6 reads an SSE answer to its end, so it sees the first byte and the whole turn, not the first
token. `scripts/ttft_probe.py` streams with httpx and times the first `token` event:

```sh
uv run --project ai_service python scripts/ttft_probe.py --base-url https://staging.example -n 1
uv run --project ai_service python scripts/ttft_probe.py --base-url https://staging.example -n 30
```

It prints each turn, then p50 and p95, and exits 1 when the p95 is not under 3 s
(`--threshold`). `-c 5` runs it beside other turns in flight; `--token` (or `MIRRA_TOKEN`) chats as
a Customer instead of guests. Turns that open with a confirmation card have no `token` event and
are listed apart.

## Reading the results

- `http_req_duration{kind:read|write|page}`: p95 per kind; `{kind:…,name:…}`: per endpoint.
- `http_req_failed`: error rate (any 4xx/5xx), must stay under 1 %.
- `cart_checkout.js`: `orders_placed` (the order count), `orders_replayed`,
  `orders_refused_stock` (must be 0), `quote_problems`, `pool_spent` (iterations after every
  variant of the pool was used), `checkout_duration` (one guest's whole checkout).
- `tryon_jobs.js`: `tryon_jobs_created`, `tryon_cached`, `tryon_queue_wait` (time a job stayed
  `PENDING`: the queue backlog), `tryon_completion` (time to `COMPLETED`), `tryon_failed`.
- DB pool (B9: "không cạn pool DB"): watch the services' logs for pool timeouts and
  `SELECT count(*) FROM pg_stat_activity` during the run; no k6 figure shows it.

## Staging Playwright

The browser flows of the same run live in `web/e2e-staging/` (config
`web/playwright.staging.config.ts`, no web server started, desktop and mobile). From `web/`:

```sh
STAGING_URL=https://staging.example pnpm exec playwright test -c playwright.staging.config.ts
```

Accounts come from `STAGING_CUSTOMER_*`, `STAGING_ADMIN_*` and optionally `STAGING_TRYON_*`
(`_EMAIL` / `_PASSWORD`); a flow whose account is missing is skipped with the reason. The list is
in `web/e2e-staging/staging.ts`. The chat flow calls the real model.
