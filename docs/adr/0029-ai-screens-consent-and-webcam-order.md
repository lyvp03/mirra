# ADR 0029: AI screens: terms version 2026-12, webcam order of steps and the small API additions (C10)

- Status: accepted by default (owner asked to continue on 2026-12-04; open to veto). Plan `docs/plans/c10-ai-screens.md`
  rev 1.
- Context: B1 `UC12`–`UC14`, `UC28`, `UC30`–`UC33`; B5 `4-1`, `5-3`, `5-4`, `7-2`; B7 `4-3`; B8 S20–S23, A12; ADRs 0014,
  0023.

## Decisions

The fifteen decisions D1–D15 of the plan's section 9 are adopted. Those that depart from or add to the design:

- **Terms "2026-12"** name every processor of a customer's photos: OpenAI (moderation), FASHN (pictures and videos,
  copies on their CDN up to three days) and Decart (live camera stream, nothing recorded by Mirra). Nothing is claimed
  about Decart's own retention until the owner has read their terms; a later bump follows if needed. Texts live in the
  web's messages keyed by version; a version without a text cannot be accepted. Versions are `YYYY-MM` (≤ 20 chars) (D1,
  D13).
- **Bumping a setting before C9**: an idempotent `core-worker set-setting KEY VALUE` writes the value with its history
  and publishes `settings.updated` (D2).
- **Webcam**: the browser asks for the camera before `POST /webcam/sessions` (B5 5-4 had the opposite order), so a
  pending permission prompt never burns the day's session; leaving the page ends the session with a `keepalive` fetch
  carrying the Bearer instead of `sendBeacon` (ADR 0023 said `sendBeacon`) (D3, D4).
- **API additions**: `JobItemOut` gains `product_id` and `size` so the history can add a result to the cart (D6).
- **UI choices**: "Lưu" becomes "Tải ảnh" plus "Đã lưu vào lịch sử" (D8); the try-on button locks after the first budget
  or provider error (D9); no single-result delete (D10); webcam hidden for guests and Staff (D14).

## Consequences

- Existing consents of "2026-11" stop counting after the bump; customers see the new text once.
- Changing `photo.retention_days` in C9 requires a terms bump, because the text quotes it.
- If time runs short, A12 is cut first, then the video part of S21.
