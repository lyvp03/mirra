# Plan: AI screens (roadmap C10: UC12–UC14, UC28, UC30–UC33; rev 1, 2026-12-04, adopted by default)

Design: B1 `2-4`, `5-2`, `5-3`, `5-5`, `UC14`, `UC28`, `UC30`, `UC32`, `UC33`; B2 `UC12`, `UC28`; B5 `4-1`, `5-2`, `5-3`,
`5-4`, `7-1`, `7-2`; B6 `4-3`, `5-5`; B7 `4-3`; B8 `screen-list` (S20–S23, A12 = "Trace AI"), `main-screen-specs` (S04,
S21, S24); B9 F1–F5, UC12 decision table R1–R5. ADRs 0003, 0012, 0013, 0014, 0021, 0023. Plans `tryon-foundations`,
`tryon-jobs`, `tryon-video-retention`, `webcam`, `outfit`, `track-p-providers`, `owner-todo` rows 2, 3, 7.

Owner decisions: D1–D15 of section 9 adopted as recommended and recorded in ADR 0029, open to the owner's veto.

## 1. Scope and what already exists

- ai_service has every B5 4-1 try-on, webcam and admin route (`api/tryon.py`, `api/webcam.py`, `api/admin.py`).
- FASHN and Decart adapters exist but are off; without a photo provider `POST /tryon/jobs` and `/video` answer 503
  `FEATURE_DISABLED`; without a realtime provider every `/webcam/*` route does (not `{available: false}`).
- `eval/dev_app.py` and `eval/dev_worker.py` mount both fakes; the fake realtime client lacks `provider`, `prompt`,
  `image_url`; both files hard-code the fakes (section 6).
- Public settings: `tryon.enabled`, `tryon.daily_image_quota` 5, `tryon.daily_video_quota` 2, `tryon.terms_version`
  "2026-11", `photo.retention_days` 30, `webcam.enabled`, `webcam.session_seconds` 20, `webcam.daily_sessions` 1;
  private `webcam.budget_seconds` 250. ai_service keeps its own default "2026-11". The seed only inserts missing keys.
- `RetentionService.purge_expired` runs daily (UC30); the web shows a notice only.
- web: `aiApi` with `raw` and `keepalive`; `readSse`; `followPayment`; try-on error codes already in messages; chat card
  schemas lack `try_on_enabled` and `action`; the product page has no try-on block; A12 does not exist.

## 2. Routes the web calls (ai_service code; base `/ai/v1`, Bearer; Customer only, e-mail verified, feature on)

| Route | Request → answer |
| --- | --- |
| `GET /tryon/consent` | `{terms_version, accepted, accepted_at \| null}` |
| `POST /tryon/consent` | `{terms_version}` (1–20) → 204; another version → `VALIDATION_ERROR` |
| `GET /tryon/photos` | `[{id, url (signed 15 min), created_at}]` |
| `POST /tryon/photos` | multipart `file` ≤ 5 MB → 201; `CONSENT_REQUIRED`, `FILE_TOO_LARGE`, `UNSUPPORTED_FILE_TYPE`, `INVALID_PERSON_PHOTO` (reason in `detail`), `PHOTO_LIMIT_REACHED` (max 3), `FEATURE_DISABLED` |
| `DELETE /tryon/photos/{id}` | 204, results made from it removed |
| `GET /tryon/quota` | `{image_remaining, video_remaining, reset_at}` |
| `POST /tryon/jobs` | `Idempotency-Key`; `{kind: IMAGE\|SET_IMAGE, photo_id, variant_ids[1..2]}` → 202 job or 200 cached result (no quota used); `CONSENT_REQUIRED`, `NOT_FOUND`, `TRYON_NOT_AVAILABLE`, `INVALID_SET`, `VALIDATION_ERROR`, `QUOTA_EXCEEDED` 429 (+ `reset_at`), `AI_BUDGET_EXCEEDED` 503, `FEATURE_DISABLED` |
| `POST /tryon/jobs/{id}/video` | `Idempotency-Key` → 202 `VIDEO` job; separate quota |
| `GET /tryon/jobs/{id}` | `{id, kind, status, items[{variant_id, product_name, color}], photo_id, source_job_id, result_url \| null, error_code \| null, created_at, completed_at}` |
| `GET /tryon/jobs/{id}/stream` | SSE `job.status`, `job.completed {job}`, `job.failed {status, error_code}`; closes on a final state or after 11 min; `: ping` 15 s |
| `GET /tryon/history?page=` | page of completed jobs whose file exists, newest first (IMAGE, SET_IMAGE, VIDEO, WEBCAM_SNAPSHOT) |
| `GET /webcam/availability` | `{available, has_session_today, has_budget, session_seconds}` |
| `POST /webcam/sessions` | `{variant_ids[1..2]}` → 201 `{id, status, max_seconds, used_seconds, started_at, provider_session}`; Decart's `provider_session = {provider, model, token, expires_at, image_url, prompt}`; `WEBCAM_DAILY_LIMIT` 429, `WEBCAM_BUDGET_EXHAUSTED` 503, `INVALID_SET`, `TRYON_NOT_AVAILABLE`, `REALTIME_PROVIDER_ERROR` 502, `CONSENT_REQUIRED` |
| `POST /webcam/sessions/{id}/end` | `{used_seconds ≥ 0}`; `SESSION_NOT_OPEN` 409 if the sweeper was first |
| `POST /webcam/sessions/{id}/snapshots` | multipart `file` → 201 `WEBCAM_SNAPSHOT` job |
| `GET /admin/conversations`, `/admin/conversations/{id}` | Admin only; list with filters `user_id, from, to, flagged`; detail with messages, actions, costs, traces with spans, `traces_available` |

## 3. Behaviour the design leaves open

1. The try-on box is a dialog over the current page (full screen at 390 px), opened through a `TryOnProvider` context
   from the product page, the chat cards and S23; closing it does not cancel a job.
2. A job uses the colour's canonical variant (first by size order); the size is asked only at "Thêm vào giỏ"; the
   colour picker offers only colours with a reference image.
3. Buttons (S04, chat cards): hidden when try-on is off, the product's `try_on_enabled` is false or the viewer is
   Staff/Admin; guest → sign-in link; unverified → disabled with the reason; webcam only when available; after
   `AI_BUDGET_EXCEEDED`/`FEATURE_DISABLED` the photo button locks with "Thử đồ tạm ngưng" (D9).
4. Consent gate on opening; `CONSENT_REQUIRED` later reopens S20 and retries once; the web accepts only a version it
   has text for.
5. Progress over SSE with the C6 follower (backoff 1–30 s, re-read after a drop); 200 cached → "Kết quả đã có, không
   trừ lượt".
6. One `Idempotency-Key` per click, reused only by an automatic retry after a network error.
7. Quota "Còn n/limit lượt"; at 0 the run button locks with `reset_at`.
8. Failed job: the code's message + "Lượt đã được hoàn"; a failed set offers per-item runs.
9. Photo errors: `INVALID_PERSON_PHOTO` shows `detail` (vi) and a shooting guide; `PHOTO_LIMIT_REACHED` lists the
   photos to delete; 5 MB and types checked before upload.
10. After the result: "Thêm vào giỏ" (size choice shared with the outfit card), "Tạo video", "Tải ảnh" + "Đã lưu vào
    lịch sử" (D8), "Thử ảnh khác".
11. Webcam: camera permission first, then `POST /webcam/sessions` (D3); refusal → photo try-on.
12. Webcam timer from the first `generationTick`; the page disconnects at `max_seconds` (or the wall clock + 5 s);
    connect failure or no tick in 5 s → `/end 0` and one retry.
13. Leaving: `fetch` with `keepalive: true` and the Bearer to `/end` (D4).
14. Snapshot: remote video → canvas → JPEG → `/snapshots`.
15. After the session: "Thêm vào giỏ", "Thử bằng ảnh".
16. Chat cards: buttons for verified Customers only; `open_tryon` auto-opens once for a live card, never on replay;
    "Thử cả set" sends both variant ids.
17. Signed URLs: `staleTime` 10 min, refetch on focus and once on a broken image.
18. S23: up to 3 photos with delete confirm; history grid, 20 per page, "còn N ngày"; no single-result delete (D10).
19. A12 at `/admin/traces` (Admin only): list with filters, detail with messages, actions, costs, span tree, Langfuse
    link, a banner when `traces_available` is false.

## 4. Consent and terms

The S20 text (vi and en) states the purpose; the processors (OpenAI moderation, FASHN pictures and videos with their
3-day CDN copies, Decart live stream with no recording by Mirra); retention after `photo.retention_days`; the daily
limits; deleting photos at any time and asking for deletion by e-mail. Texts live in `messages/*.json` under
`tryon.terms` keyed by version; a version without a text cannot be accepted. This milestone ships version "2026-12"
(D1), changes the core and ai_service defaults, bumps existing databases (D2), and keeps the "2026-11" text.

## 5. web

| Piece | Content |
| --- | --- |
| `lib/tryon/{schemas,api}.ts` | zod mirrors of the ai_service schemas; one function per route; multipart via `FormData` |
| `lib/sse/follow.ts` | generic follower extracted from `payment-stream.ts` (payment tests unchanged); `followJob` |
| `lib/catalog/settings.ts` | public settings for webcam, quotas, terms version, retention, webcam seconds |
| `lib/tryon/context.tsx` | `TryOnProvider`, `useTryOn().open({items, kind, mode})` in `(shop)/layout` |
| S20 `components/tryon/consent-dialog.tsx` | section 4 |
| S21 `components/tryon/*` | rules 1, 2, 5–10, video on the same stream |
| S22 `components/tryon/webcam-view.tsx`, `lib/tryon/realtime.ts` | rules 11–15; `@decartai/sdk` loaded lazily for `provider: "decart"`; a fake client for `provider: "fake"` |
| S04 entry `components/tryon/tryon-entry.tsx` | "Thử bằng ảnh", "Thử qua webcam" in the states of rule 3 |
| Chat cards | `try_on_enabled`, `action` optional with defaults; buttons and auto-open per rule 16 |
| S23 `(shop)/account/try-on` | rule 18; account menu "Thử đồ của tôi" |
| A12 `(admin)/admin/traces` | rule 19; Admin-only sidebar entry |

## 6. Dev setup

With the fakes: core + worker, `ai_service` `dev_app` and `dev_worker` with `CORE_API_BASE_URL`, `JWKS_URL`, MinIO,
`PHOTO_MODERATION=off` (or an OpenAI key), `TRYON_POLL_SECONDS=2`, `WEB_ORIGIN`; a verified Customer and a product with
`try_on_enabled`. ai_service eval changes: `FakeRealtimeProvider` answers `{provider: "fake", model, token, prompt,
image_url: null}`; `dev_app`/`dev_worker` prefer configured providers and fall back to the fakes. With the real
providers: owner-todo rows 2–3; FASHN needs a public webhook URL; Decart's `allowedOrigins` is `WEB_ORIGIN` and MinIO
must answer CORS for the presigned image.

## 7. Tests

WTRY-01 schemas and follower; WTRY-02 S20; WTRY-03 S21; WTRY-04 entry states (R1–R5); WTRY-05 chat cards; WTRY-06 S22
with a mocked Decart SDK and `getUserMedia`; WTRY-07 S23; WTRY-08 A12 and the payment follower still green; WTRY-E2E
Playwright with the AI mock (consent → upload → job → result → cart at 390 px too; quota and failure; "Thử cả set";
video; webcam with the fake client and Chrome fake media flags; S23 delete; A12); a click test on the fakes.

## 8. Commits (each green)

plan and ADR 0029 → `feat(ai_service): fake realtime provider names itself, dev app prefers configured providers` →
`feat(core_api): try-on terms version 2026-12` → `refactor(web): one SSE follower for payments and try-on jobs` →
`feat(web): try-on API layer and the consent dialog (S20)` → `feat(web): photo and set try-on (S21)` → `feat(web):
try-on entry on the product page and the chat cards` → `feat(web): my photos and history (S23)` → `feat(web): webcam
try-on (S22)` → `feat(web): AI trace viewer (A12)` → browser flows and progress.

## 9. Decisions (adopted; ADR 0029)

| ID | Gap | Decision |
| --- | --- | --- |
| D1 | Consent text; Decart retention unknown | Version "2026-12" naming OpenAI, FASHN (3-day CDN) and Decart (live stream, no recording by Mirra), no claim about Decart's own retention; bump again after the owner reads Decart's terms |
| D2 | Bumping `tryon.terms_version` before C9's settings editor | Change the defaults and add an idempotent `core-worker set-setting KEY VALUE` that writes history and publishes `settings.updated` |
| D3 | B5 5-4 opens the session before the camera prompt | Camera first, then the session |
| D4 | `sendBeacon` cannot carry the Bearer | `fetch` with `keepalive: true`; the sweeper is the fallback |
| D5 | `open_tryon` card has no colour | Open on the first try-on colour with the picker visible |
| D6 | S23 "Thêm vào giỏ" needs the product | Additive `product_id` and `size` on `JobItemOut` in ai_service |
| D7 | `INVALID_PERSON_PHOTO` reasons are Vietnamese `detail` | `detail` on vi, the generic guide on en |
| D8 | "Lưu" while results are saved automatically | "Tải ảnh" + "Đã lưu vào lịch sử" |
| D9 | Budget or missing provider unknown in advance | Lock the button after the first such error |
| D10 | No single-result delete route | Not offered |
| D11 | A12 filters by user id only | UUID field now; C9's customer list links to it |
| D12 | Retention days in the consent text | Interpolated; changing `photo.retention_days` needs a terms bump (noted for C9) |
| D13 | `terms_version` max 20 vs core's 50 | Versions `YYYY-MM`; core aligned to 20 |
| D14 | Webcam from guest or Staff chat cards | Hidden |
| D15 | Short on time | Cut A12 first, then the video part of S21 |

## 10. Progress

2026-12-05: built, tested and pushed (branch `feat/core-api-foundation`).

- ai_service (`222c077`, `08b964d`): fake realtime provider names itself, dev app prefers configured providers, job
  items carry `product_id` and `size`; the Decart token path corrected to `/v1/client/tokens` from the SDK's code.
- core_api (`262072c`): `core-worker set-setting`, terms default "2026-12" (≤ 20 characters).
- web (`4353ffa`): one SSE follower, S20 with the "2026-12" text, S21 with video, entries on the product page and the
  chat cards, S23, S22 with `@decartai/sdk` 0.2.14 and a fake client, A12. Two real UI bugs fixed on the way (the
  consent dialog under the box's overlay; the trace detail crashing on the server). Playwright 187 at the time.
- Owner: run the terms bump on each database (owner-todo 7b); read Decart's terms; give a contact e-mail if the
  consent text should name one.
- Not done: a click test on the fake providers with a verified Customer.
