# Plan: administration (roadmap C9: UC24–UC27, UC11; rev 1, 2026-12-05, adopted by default)

Design: B1 `UC11`, `UC24`, `UC26`, `UC27`, `2-6`, `6-2`; B2 `UC11`, `UC24`, `UC25`, `UC26`, `UC27`; B3 `3-4`; B4 `users`,
`auth-tokens`, `reviews`, `settings-setting-history`, `ai-cost-records`, `7`, `8-1`, `8-2`; B5 `2-1`, `2-5`, `3-1`
(`/auth/password/set`), `3-2` (`/products/{slug}/reviews`, `POST /orders/{code}/reviews`), `3-3` (`PATCH
/admin/reviews/{order_id}/{variant_id}`), `3-4`, `4-3` (`/usage/summary`), `6-2` (`settings.updated`, `STAFF_INVITE`),
`7-1`, `7-2`; B6 `3-1` (`AccountAdminService`, `OneTimeTokenService`), `3-2` (`ReviewService`), `3-4` (`ReportService`,
`SettingsService`, `SettingSchemaRegistry`, `AiUsageClient`), `4-5` (`UsageService`), `7-2`; B7 `4-2`, `4-3`, `4-4`
(`sales_report`); B8 A08–A11, S18, S19, S04. ADRs 0015, 0027, 0028, 0029.

Owner decisions: D1–D25 of section 9 adopted as recommended and recorded in ADR 0030, open to the owner's veto.

Code facts: `SettingsService.update` validates, writes history and publishes `settings.updated`; `DbSettingsProvider`
reads the database each call; `AuthService.set_password` turns INVITED into ACTIVE (`SET_PASSWORD` token 24 h);
`end_sessions_and_links` exists; `ProductCard.rating_avg/count` is hard-coded; ai_service has `SettingsConsumer`, the
`ai:settings` Redis cache (TTL 3600) and `/internal/v1/usage/summary`; compose does not set ai_service's
`INTERNAL_SERVICE_KEY` and core has no ai URL or key; no `reviews` table, no `STAFF_INVITE` template, no `/set-password`
page.

## 1. core_api

| Layer | Content |
| --- | --- |
| Database | Migration 0009: `reviews(order_id, variant_id)` PK, FK `order_items` ON DELETE CASCADE, `rating smallint CHECK 1–5`, `content text NULL`, `hidden bool DEFAULT false`, `created_at`; index `auth_tokens (user_id, kind)` (B4 8-1). Ratings computed (D15) |
| domain | settings registry `keys()`, `json_schema(key)`, `group(key)`, `cross_check` for the retention/terms rule (D20); `StaffGuard.check` (SELF, LAST_ADMIN, D4); `next_status_on_unlock`; `short_author` ("Anh N.", D13); `ReviewRule.check` (`REVIEW_NOT_ALLOWED`, `ALREADY_REVIEWED`), `MAX_REVIEW_CHARS = 2000`; `ReportPeriod` (1–366 Vietnam days), `csv_cell` (formula escaping), `build_csv` (D18) |
| repositories | users: `search_customers`, `customer_stats`, `staff`, `active_admin_count` (advisory lock `admins`); `AuthTokenRepository.latest`; `ReviewRepository`: `eligible_item` (read-only over orders, B6 7-2), `add`, `list_public`, `admin_list`, `get_locked`, `ratings`, `for_order`; orders: `revenue_by_status`, `revenue_by_day`, `top_products`, `bought_after` (D17); `SettingHistoryRepository.page` (with `previous`); `SizeChartRepository.get`, `update` |
| services | `AccountAdminService`: `search_customers`, `get_customer`, `set_customer_locked`, `list_staff`, `invite_staff`, `resend_invitation`, `update_staff`, `set_staff_locked`. `ReviewService`: `create`, `list_for_product`, `admin_list`, `set_hidden`. `ReportService`: `summary`, `export_csv`. `SettingsService`: `list_all`, `history`, the D20 rule (also in `core-worker set-setting`). `CatalogService` fills `rating_avg/count`; `OrderService._detail` adds `review` per item; size-chart editing (D23) |
| adapters | `HttpAiUsageClient` (3 s timeout, `X-Service-Key`, traceparent; `None` on failure), `FakeAiUsageClient`; template `staff_invite.html`, subject "Lời mời tham gia quản trị Mirra"; `SET_PASSWORD` mails `STAFF_INVITE` with the `/set-password` link |
| config, compose | core `AI_SERVICE_URL`, `AI_SERVICE_KEY`; ai_service `INTERNAL_SERVICE_KEY` set to it (D19) |
| api | `admin_accounts.py`, `admin_reports.py`, `admin_settings.py`, `reviews.py`, review routes in `admin_products.py`; schemas with `extra="forbid"` |

## 2. Endpoints (`/api/v1`; B5 1-3 pages, `page_size ≤ 100`; Staff = STAFF or ADMIN)

| Route | Body and answer |
| --- | --- |
| `GET /admin/customers` (Staff, D1) | `?q=&status=ACTIVE\|LOCKED&page=&page_size=` → page of `CustomerRow = {id, email, full_name, phone, status, locked_reason, email_verified, created_at, order_count, total_spent, last_order_at}`; `q` ≤ 100 matches name or e-mail substring or phone prefix; newest first |
| `GET /admin/customers/{id}` (Staff) | `CustomerRow + {recent_orders: [{id, code, status, total, created_at}] (10), orders_by_status}`; non-customer → `NOT_FOUND` |
| `POST /admin/customers/{id}/lock` (Admin) | `{reason 1–255}` → 200 `CustomerRow`; LOCKED, refresh tokens and links revoked; idempotent |
| `POST /admin/customers/{id}/unlock` (Admin) | `{}` → 200; ACTIVE, reason cleared |
| `GET /admin/staff` (Admin) | page of `StaffRow = {id, email, full_name, phone, role, status, locked_reason, created_at, is_self, invitation: {expires_at, expired} \| null}` |
| `POST /admin/staff` (Admin) | `{email, full_name 1–100, phone?, role: STAFF\|ADMIN}` → 201 INVITED, `SET_PASSWORD` link, `STAFF_INVITE` after commit; used e-mail → `EMAIL_TAKEN` (D6) |
| `POST /admin/staff/{id}/invitation` (Admin, D5) | 202; INVITED only; older links revoked, new 24 h link |
| `PATCH /admin/staff/{id}` (Admin) | `{full_name?, phone?, role?}`; e-mail read-only (D7); a role change revokes refresh tokens (D8); self-demotion or the last Admin → `VALIDATION_ERROR` with `extensions.reason` (D4) |
| `POST /admin/staff/{id}/lock`, `/unlock` (Admin) | `{reason?}`; lock revokes sessions and links, refuses self and the last Admin; unlock → ACTIVE, or INVITED with a new link when no password was ever set |
| `POST /auth/password/set` | exists: `{token, password}` → 204, ACTIVE and verified |
| `GET /admin/settings` (Admin) | `{items: [{key, group, value, default, public, schema, updated_at, updated_by: {id, full_name} \| null}]}` (D21) |
| `PUT /admin/settings/{key}` (Admin) | `{value, terms_version?}` → 200 `{key, value, public, changed}`; `UNKNOWN_SETTING` 404, `INVALID_SETTING_VALUE` 422 (`extensions.reason: TERMS_BUMP_REQUIRED`, D20) |
| `GET /admin/settings/{key}/history` (Admin) | page of `{value, previous, created_at, actor}`, newest first |
| `GET/PUT /admin/size-charts/{id}` (Admin, D23) | `{name, measurements: {measures, rows}}` |
| `GET /admin/reports/summary` (Admin) | `?from=&to=` (Vietnam days, 1–366) → `ReportSummary` (below); keeps every key the fake has |
| `GET /admin/reports/export` (Admin) | `?from=&to=&format=csv` → CSV with BOM, `Content-Disposition` `mirra-bao-cao-{from}_{to}.csv` |
| `POST /orders/{code}/reviews` (owner) | `{variant_id, rating 1–5, content? ≤2000}` → 201 `ReviewOut`; other's/unknown order → `NOT_FOUND` (D12); not DELIVERED or line missing → `REVIEW_NOT_ALLOWED`; twice → `ALREADY_REVIEWED`; guest → `UNAUTHENTICATED` |
| `GET /products/{slug}/reviews` (Public) | page of `ReviewOut = {rating, content, created_at, author, color, size}`, visible only, newest first |
| `GET /admin/reviews` (Staff, D14) | `?product_id=&hidden=&rating=&page=` → page of `AdminReview = {order_id, order_code, variant_id, product_id, product_name, color, size, rating, content, hidden, created_at, author: {id, full_name, email}}` |
| `PATCH /admin/reviews/{order_id}/{variant_id}` (Staff) | `{hidden}` → 200 `AdminReview`, audit line |
| Changed shapes | `OrderItemOut.review: {rating, content, hidden, created_at} \| null`; `ProductCard.rating_avg` (1 decimal, null without reviews), `rating_count` |

`ReportSummary = {from, to, revenue (DELIVERED items + shipping), order_count, delivered_count, aov | null,
orders_by_status, revenue_by_day: [{date, revenue, orders}] (every day), top_products: [{product_id, slug, product_name,
quantity, revenue}] (10), ai: {tryon_jobs, webcam_seconds, conversations, costs, by_day, budget} | null, tryon_conversion:
{tried, bought, rate} | null}`; orders count by `created_at` in the period (D16).

## 3. Behaviour the design leaves open

1. Settings propagation: core reads the database per use; after commit `settings.updated {key}` makes ai-service and
   ai-worker drop `ai:settings`; its TTL falls from 3600 to 60 s (D22); an unchanged value writes and sends nothing.
2. Lock: one unit of work locking the user row, status and reason, `end_sessions_and_links`; login and refresh answer
   `ACCOUNT_LOCKED`; access tokens live ≤ 15 min; orders, carts, conversations unchanged; no e-mail (D9).
3. Last Admin: every staff write takes `pg_advisory_xact_lock('admins')` and counts active admins after the change.
4. Invitations: INVITED (24 h link) → password → ACTIVE; resend revokes older links; lock revokes; unlock → INVITED with
   a new link or ACTIVE; e-mails never freed (B4 8-2).
5. Reviews: one per order line, never edited; stays on a later RETURNED order; a hidden review shows its author "Không
   hiển thị công khai"; no event (the index carries no rating; tools read `rating_avg/count` live).
6. Reports: read-only aggregates in Vietnam days; ai_service called in parallel with a 3 s timeout, `ai` and
   `tryon_conversion` null on failure (UC26 2a); the CSV uses the same summary.
7. Audit: `setting_history.actor_id` and `accounts.audit` / `catalog.audit` log lines.

## 4. Rules

| Situation | Rule | Source |
| --- | --- | --- |
| Customers | Staff and Admin read; Admin locks and unlocks | B1 UC24, 2-6, B5 3-4 (D1) |
| Lock a customer | Reason required; refresh tokens and links revoked; orders unchanged | B1 UC24.2, B5 2-1 |
| Staff, invitations, roles | Admin only; STAFF or ADMIN; e-mail unused; never yourself; ≥ 1 active Admin | B1 UC25.1 (D3, D4) |
| Invitation link | `SET_PASSWORD`, 24 h, one use, `/set-password` | B4, B5 3-1, B6 3-1 |
| Reports, settings, size charts | Admin only | B5 3-4, B1 UC27 |
| Writing a review | Signed-in owner of a DELIVERED order, one per line, 1–5 stars, text optional | B1 UC11.1, B4, B5 3-2 |
| Hiding a review | Staff or Admin; hidden ones leave the list and the average | B1 UC11.2, B5 3-3 |
| Setting value | Registry schema; `UNKNOWN_SETTING`, `INVALID_SETTING_VALUE` | B5 7-2, 7-1 |
| Setting takes effect | Immediately in core; within seconds in ai_service | B1 UC27, B5 6-2 |

## 5. web (admin desktop only)

| Screen | Content |
| --- | --- |
| Shell | Sidebar: "Khách hàng" (Staff), "Nhân viên", "Báo cáo", "Cấu hình" (Admin) |
| A08 `/admin/customers`, `[id]` | Search and status in the URL; detail with orders by status and the last 10 (to A02); "Xem mọi đơn" → `/admin/orders?q=<email>`; "Trace AI" → `/admin/traces?user_id=` (Admin); lock dialog with reason, unlock |
| A09 `/admin/staff` | Role, status, invitation state; "Mời nhân viên" dialog; edit; "Gửi lại lời mời"; lock, unlock; disabled for yourself; refusals explained |
| `(auth)/set-password` | The reset form against `POST /auth/password/set` with invitation texts, then `/login` |
| A10 `/admin/reports` | Period presets in the URL; StatCards; revenue-by-day and orders-by-status bars in CSS/SVG (D24); top 10; AI block (cost by feature and day, budget meter warning at 80 %, try-on, webcam, conversations, conversion; "Tạm thời không có dữ liệu" when null); "Xuất CSV" via Blob |
| A11 `/admin/settings` | Groups by prefix plus "Bảng size"; editors per kind from `schema`; terms-version select (only versions with a text); lat/lng; tier, surcharge and free-shipping tables; public badge, default, changed by/at, Save, "Khôi phục mặc định", "Lịch sử" drawer; warnings (terms, retention D20, budget below this month's spend); size-chart editor |
| S18 + S19 | DELIVERED lines show "Đánh giá" (or the stars); S19 modal with photo, 5-star radio group, textarea with counter; errors by code; none on S10 |
| S04 + A04 | Stars, average and count by the name linking to `#danh-gia`; a reviews block after "Mirra phối cùng" (first page server-rendered, "Xem thêm"); A04 "Đánh giá" tab with hide/show |

## 6. ai_service

| Change | Why |
| --- | --- |
| `CoreSettingsProvider` TTL 3600 → 60 s | rule 1, D22 |
| `UsageService.summary` adds `tryon_pairs: [{user_id, variant_ids, first_at}]` (completed jobs, ≤ 5000) | D17 |
| `sales_report` takes the first 5 of `top_products`, adds AOV; arguments unchanged | B7 4-4, D16 |
| Fake `/admin/reports/summary` with every key of section 2 (`ai: null`, `tryon_conversion: null`, 1–366 days); fake order items gain `review: null` | core_api/CLAUDE.md |
| Compose sets ai_service's `INTERNAL_SERVICE_KEY`, documented in `.env.example` | D19 |

## 7. Contract cases

CON-23 (fake and real): `GET /admin/reports/summary` for a fixture-only window (keys, types, revenue,
`orders_by_status`, first 5 `top_products`). CON-24 (fake and real): every `GET /orders/{code}` item has `review`.
CON-25 (real only): Admin `PUT /admin/settings/chat.customer_daily_limit` reaches `/internal/v1/settings` and the stream;
restored afterwards. CON-26 (real only): core calls ai `/internal/v1/usage/summary` with its key; a wrong key →
`UNAUTHENTICATED`.

## 8. Tests and commits

ADM-01 domain; ADM-02 settings API (incl. concurrent PUTs and D20); ADM-03 customers and locks; ADM-04 staff invitations
(incl. concurrent mutual locks); ADM-05 reports (DELIVERED-only revenue, zero-filled days, ai down → null, CSV); ADM-06
reviews (eligibility matrix, ratings everywhere); ADM-07 size charts and migration 0009; ADM-20 ai_service; WADM-01..06
web; E2E `scripts/e2e_settings.py` (the exit: quota, chat limit and `tryon.enabled` take effect without a restart).

Commits: plan and ADR 0030 → reviews table and ratings → customer lookup and locks → staff invitations → settings editor,
history and size charts → sales report with AI usage and CSV → ai_service try-on pairs and report parity, CON-23..26 →
web customers and staff with set-password → reports → settings editor → reviews → E2E and progress.

## 9. Decisions (adopted; ADR 0030)

| ID | Decision |
| --- | --- |
| D1 | Staff read customers; Admin locks |
| D2 | B5 7-1 codes, not B2's |
| D3 | Invite as STAFF or ADMIN |
| D4 | Self-lock or last Admin → `VALIDATION_ERROR` with `extensions.reason: SELF \| LAST_ADMIN` |
| D5 | `POST /admin/staff/{id}/invitation` resends; revoke = lock; unlock of a never-activated account → INVITED with a new link |
| D6 | A customer's e-mail → `EMAIL_TAKEN`; no promotion |
| D7 | Staff e-mail read-only |
| D8 | A role change revokes refresh tokens |
| D9 | No mail on lock or unlock |
| D10 | No account deletion |
| D11 | One review per order line; guests cannot review; no edit or delete; no time limit |
| D12 | Someone else's or an unknown order → `NOT_FOUND` |
| D13 | Author shown as given name + family initial |
| D14 | `GET /admin/reviews` for moderation, in the A04 tab |
| D15 | Ratings computed live, 1 decimal, no column, no event |
| D16 | Report by order `created_at` in Vietnam days; revenue = DELIVERED items + shipping; top 10 (tool shows 5); 1–366 days |
| D17 | Try-on conversion from ai's `tryon_pairs` and core's orders after the first try-on |
| D18 | CSV UTF-8 with BOM, four sections, formula escaping |
| D19 | `AI_SERVICE_URL`/`AI_SERVICE_KEY` in core, `INTERNAL_SERVICE_KEY` in ai_service (one key per direction) |
| D20 | Lowering `photo.retention_days` is free; raising it needs a newer `terms_version` in the same PUT (two history rows, two events, one unit of work) |
| D21 | Core sends each key's JSON schema; the web builds editors per kind |
| D22 | ai settings cache TTL 60 s plus invalidation on the event |
| D23 | Size charts edited by Admin in A11; logged, no history |
| D24 | Charts in CSS/SVG, no new dependency |
| D25 | After C9 the owner's Admin invites Staff in A09; the assistant still creates no privileged account |

## 10. Progress

2026-12-05: built, tested and pushed (branch `feat/core-api-foundation`).

- core_api (`093054b`): reviews and ratings, customers and locks, staff invitations, settings editor with history and the
  retention/terms rule, size charts, the sales report with AI usage and CSV. 1762 tests.
- ai_service (`093054b`): settings cache 60 s, try-on pairs, report parity, CON-23..26; `contract_core.py` now starts
  ai_service beside core. Contract run: 153 real cases, 0 failed.
- web: A08–A11, /set-password, S19 and the product reviews, review moderation in A04. 740 unit tests; Playwright 192
  plus the C9 cases.
- Choices kept: refresh after a lock answers 401 (revoked token) while login answers `ACCOUNT_LOCKED`; resend to a
  non-invited account is `VALIDATION_ERROR` with `reason: NOT_INVITED`; "Khôi phục mặc định" fills the editor and waits
  for Lưu; S19 has no photo upload (no route).
- Not done: click tests of the admin screens need the owner's Admin login (owner-todo row 8; after C9 the owner can
  invite Staff from A09); `scripts/e2e_settings.py` (the exit is covered by CON-25 and the settings tests).
- 2026-12-19: the admin screens were click-tested with a real Admin; findings and fixes in
  `docs/evidence/click-tests/README.md`.
