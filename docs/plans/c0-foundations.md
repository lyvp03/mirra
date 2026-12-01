# Plan: foundations of core_api and web (roadmap C0, rev 1, 2026-12-01)

Design: B3 `1-4`, `2-2`, `2-4`, `5-2`, `5-4`, `5-5`; B5 `1-1`..`1-5`, `7-1`; B6 `2`, `7-3`; B4 `1-2`; B8
`ui-standardization`, `component-library`. No business feature: C0 delivers two projects that start, are tested and
run in CI.

## 1. core_api (Python 3.12, uv)

```
core_api/
  src/core_api/{api, schemas, services, domain, repositories, models, adapters, workers, core}
  src/core_api/{main.py, composition.py}
  migrations/   tests/{unit, integration}   Dockerfile   pyproject.toml   .env.example   CLAUDE.md   README.md
```

| Piece | Content (names from B6 `2`) |
| --- | --- |
| `core/` | `Settings`, `UnitOfWork` + `SqlAlchemyUnitOfWork` (`after_commit`, `advisory_lock`), `Repository[T]` + `Page`, `AppError` with every core code of B5 `7-1`, `CurrentUser`, `SettingsProvider` (interface), `StreamConsumer`, logging, telemetry; `EventPublisher`, `JobQueue` (`RedisStreamPublisher`), `Notifier` (`RedisPubSubNotifier`), `IdempotencyStore.get(key, scope)` / `save(key, scope, response, ttl)` (`RedisIdempotencyStore`), all in `core` as B6 `2` places them |
| `domain/` | `Role` |
| `api/` | `/health`, problem+json handlers, general per-IP rate limit (B5 `1-5`), CORS for `http://localhost:3000` when `ENV=dev` only (B5 `1-1`), OpenAPI under `/api/v1` in dev |
| Database | schema `core`, role `mirra_core` (`docker/postgres/init-core.sh`), Alembic with its own version table; tests use `mirra_test` |
| Checks | ruff (C901 10), import-linter (B6 `7-3`), pytest, coverage setting |

The classes follow `ai_service/core`, copied and adapted: each service owns its copy (B6 `2`).
`ObjectStorage`/`MinioStorage` moves to C2, the first milestone that stores a file (see section 4).
Settings read `core_api/.env` only: the root `.env` holds the AI service's `DATABASE_URL`.

## 2. web (Next.js, Node 24, pnpm)

| Piece | Content |
| --- | --- |
| Versions | Next 16, React 19, TypeScript **6.0** and ESLint **9**: the lint plugins do not support TypeScript 7 or ESLint 10 yet. Tailwind 4, shadcn/ui, TanStack Query, zod, next-intl; Zustand arrives with the cart (C4) |
| Routes | `app/(shop)` with its layout and a placeholder home page; `(auth)` and `(admin)` arrive with their screens |
| Language | next-intl, `vi` (default) and `en`, chosen by cookie, no locale in the URL, so routes stay as B3 lists them |
| Tokens | colors, fonts (Plus Jakarta Sans, Dancing Script), type scale, radius, grid and the 768 px breakpoint of B8 as CSS variables |
| Components | those the shop layout needs: Logo, PromoBar, Header, Footer, Button, Skeleton. Each later milestone adds its own |
| `lib/` | one API client factory, two instances `coreApi` and `aiApi`; problem+json becomes `ApiError` with `code`; messages per code in both languages. Token attach and refresh: C1. SSE client: C3 |
| Checks | eslint, `tsc --noEmit`, Vitest + Testing Library, Playwright smoke (desktop and 390 px), `next build` |
| Image | `web/Dockerfile`, standalone output |

## 3. Shared

- compose: `core-migrate`, `core-api` (8000) and `web` (3000) in the `app` profile; Caddy routes `/api` to core,
  `/ai` to the AI service and `/` to web; `/internal` stays closed.
- `ai_service`: the same dev-only CORS, or the web cannot call it from port 3000.
- CI: jobs `core_api` and `web`.
- Root `CLAUDE.md`: current phase, commands, rules for core and web.
- Existing dev database: run the new init script once as superuser (adds a role and grants; deletes nothing).

## 4. Points to know

1. The `ai_service` CI job stays red until the object store is decided (roadmap section 7). C0's new jobs need no
   object store. The decision is needed before C2, which uploads the product photos.
2. The B8 mockup and design system artifacts cannot be opened with the signed-in account. C0 uses the B8 text;
   screenshots of S01–S04 are needed before C2.
3. **To decide in C1:** B3 `2-4` puts a role guard for `/admin` in the Next middleware (`proxy.ts` since Next 16),
   but B5 `2-1` keeps the access token in memory and sends the refresh cookie only to `/api/v1/auth`. A page
   request carries neither, so that guard cannot know the role. Proposal then: guard in the browser (the API
   checks every call anyway), recorded in an ADR.
4. `ai_service` names its idempotency methods `get`/`put`, B6 says `get`/`save` with a scope. core follows B6;
   the AI service is listed to be fixed.

## 5. Tests

| ID | Checks |
| --- | --- |
| CF-01 | `/health` reports each dependency |
| CF-02 | problem+json shape, validation errors, unknown code refused |
| CF-03 | unit of work: commit, rollback, `after_commit` only after a commit, advisory lock |
| CF-04 | repository get, add, delete, page |
| CF-05 | stream publish and consume, retry, dead letter; pub/sub |
| CF-06 | idempotency per key and scope |
| CF-07 | rate limit, CORS in dev only, `traceparent` continued |
| CF-08 | migrations up, down, up as the limited role; `mirra_core` cannot read schema `ai` |
| WF-01 | problem+json to `ApiError` and a message in both languages |
| WF-02 | both message files have the same keys |
| WF-03 | layout renders; language switch |
| WF-04 | Playwright: home page on desktop and mobile |

## 6. Order and commits

1. core skeleton, errors, health → 2. database and unit of work → 3. Redis pieces → 4. rate limit, CORS,
telemetry → 5. web skeleton and tokens → 6. layout, i18n, API client → 7. containers and Caddy → 8. CI and
`CLAUDE.md`. One Conventional Commit per step, each with its tests green.

## 7. Progress

2026-12-01:

- Done and committed: core skeleton, database, stream and Redis classes (45 tests, also on a new Postgres); the
  web (unit and browser tests); dev CORS in `ai_service`; CI jobs for core and web (their commands pass locally).
  A fix found on the way: both services sent an idle notification before the tick had passed.
- Checked, not committed: Caddy routes `/`, `/api` and `/ai` and closes `/internal` (14 of 14 checks, services
  running on the host).
- Written, not checked: Dockerfiles and the compose app services. Building the images downloads a few hundred
  MB, postponed until there is a fast connection.
- Open for the exit criterion: the image build, and a green CI (`ai_service` job: object store, roadmap section 7).

The mockups are available on the owner's machine (section 4, point 2 no longer holds).

Choices made while building:
- The Next.js template turns on `cacheComponents`; it is off, because the language cookie is read on every page.
- pnpm refuses releases younger than a day (`minimumReleaseAgeStrict`); two very new packages are pinned one
  or more releases back instead of being excluded.
