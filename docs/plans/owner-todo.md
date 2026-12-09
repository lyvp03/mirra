# Owner to-do: what only the owner can do (kept up to date per milestone)

One list of the steps the assistant cannot take: accounts, money, keys, decisions about the real world. Each row
says what the code already does without it and what unlocks when it is done. Written 2026-12-04; add rows at the
bottom and strike done ones.

## Accounts, keys and money

| # | What | Why / where it is used | Until then | Unlocks |
| --- | --- | --- | --- | --- |
| 1 | **payOS account** (payos.vn): create the merchant account, take `client_id`, `api_key`, `checksum_key`; put them in `core_api/.env` as `PAYOS_CLIENT_ID`, `PAYOS_API_KEY`, `PAYOS_CHECKSUM_KEY`, set `PAYMENT_GATEWAY=payos`; confirm the webhook URL once from a public address (`core-worker confirm-webhook --url https://<host>/api/v1/payments/payos/webhook`, needs the server of row 9 or a tunnel) | C6, ADR 0026 D1/D2 | the fake gateway (`PAYMENT_GATEWAY=fake`, default) runs every flow and the demo | the live check with a 1,000 ₫ order (`scripts/e2e_payments.py --live`, to be written then), the `[payOS: verify]` facts settled in ADR 0026 (signature string, `expiredAt` unit, description length, duplicate `orderCode`, payment page URL) |
| 2 | **iKawn API key** (platform.ikawn.com; 300 free credits for a verified account, then 10 USD minimum top-up): `IKAWN_API_KEY` and `REALTIME_PROVIDER=ikawn` in `ai_service/.env`; in iKawn Settings → Privacy turn off saving recordings. Replaces Decart since 2026-12-09 (the owner could no longer sign in at platform.decart.ai; that adapter stays selectable) | C10 webcam, ADR 0033 | availability stays false, the fake provider serves tests | the webcam screen S22 on the real provider; the consent text naming Decart |
| 3 | **FASHN top-up** (7.50 USD minimum, help.fashn.ai): `FASHN_API_KEY`, `FASHN_WEBHOOK_SECRET` (any long random string) and `TRYON_PROVIDER=fashn` in `ai_service/.env` | C10 photo and video try-on, ADR 0023 | try-on routes answer FEATURE_DISABLED; adapters are unit-tested against mocked HTTP | the B9 provider benchmark (10 person photos × 6 products, two graders) and UC12/UC13/UC32 on the real provider |
| 4 | **OpenAI and Gemini keys** are already in place for chat, moderation and embeddings; keep an eye on the balance (chat tests cost a few cents per message) | C3 | — | — |

## Facts only the owner knows

| # | What | Why | Until then |
| --- | --- | --- | --- |
| 5 | **Exact warehouse coordinates** for `shipping.warehouse_location` (settings, Admin UI in C9 or seed default) | the distance-tier fee (C5, ADR 0025 D1) | the approximate Hoàng Mai point of ADR 0022 |
| 6 | **Deadline of the thesis** (roadmap D1) | fixes the order of C7–C11 and the cut list | the roadmap's default order |
| 7 | **Consent text version** (`tryon.terms_version`) once rows 2–3 are done: the text must name OpenAI (moderation), Decart (camera stream) and FASHN (photos, results kept three days on their CDN) | ADR 0014, 0023 | the dev text "2026-11" |
| 8 | **Staff and Admin accounts** for manual tests: from `core_api/` run `uv run python -m core_api.workers create-admin` with `ADMIN_EMAIL`, `ADMIN_PASSWORD` (and optionally `ADMIN_FULL_NAME`) set in `core_api/.env` or the shell; staff invitations come with C9. The assistant is not allowed to create accounts with privileges on its own (blocked 2026-12-04) | the C7 admin screens (orders, refunds, inventory, ledger) can only be click-tested with an Admin login; give the assistant the test account's e-mail and password, or test them yourself | the admin flows are covered by API, unit and mocked browser tests only |

| 7b | **Bump the try-on terms on every existing database** once the C10 web (with the "2026-12" text) is deployed: from `core_api/` run `uv run python -m core_api.workers set-setting tryon.terms_version 2026-12` (idempotent; in production `deploy/deploy.sh first` does it, or `docker compose -f deploy/compose.prod.yml run --rm core-worker python -m core_api.workers set-setting tryon.terms_version 2026-12`). Customers then accept the new text once | ADR 0029 | old consents ("2026-11") keep working |

## Release (C11)

| # | What | Why |
| --- | --- | --- |
| 9 | **Server and domain** (roadmap D7), TLS, `PUBLIC_WEB_URL`, `PUBLIC_BASE_URL`; staging for the load tests | production compose, payOS webhook, e-mails with real links |
| 10 | **SMTP provider** (roadmap D6): `SMTP_HOST`, user, password, sender | today every e-mail is a file in `core_api/.outbox/` |
| 11 | **Container images**: `docker compose --profile app up -d --build` has not been run on this machine yet (held for Wi-Fi); first build downloads base images | B3 5-2, commit `c047a24` |
| 12 | **CI is red** since 2026-11-30: the `minio/minio` image left Docker Hub; replacing the image departs from B3 5-2 and needs an ADR and the owner's choice of image (e.g. `quay.io/minio/minio` or `bitnami/minio`) | the integration tests do not run in CI |
| ~~13~~ | ~~B5 `mirra-openapi.yaml`~~ Done 2026-12-09: dropped; the generated documents in `docs/api/` replace it (ADR 0031) | the contract comparison of C11 |
| 14 | **Secrets rotation before the defence**: the dev keys of this machine (`mirra_internal_dev`, dev JWT key pair, fake payOS checksum) must not reach the server | B3 5-4 |

## Evaluation for the thesis text

| # | What | Why |
| --- | --- | --- |
| 15 | Run the frozen test split of the agent evaluation and re-score 20 % by hand (two graders); 20 outfit requests judged by hand | B7 7, B9 |
| 16 | Fill the B9 provider benchmark table after rows 2–3 | B9, ADR 0023 item 10 |
| ~~17~~ | ~~Decide whether the UI click-test reports are kept as evidence~~ Done 2026-12-09: scenarios and results in `docs/evidence/click-tests/` (screenshots on disk only, git-ignored) | thesis appendix |
