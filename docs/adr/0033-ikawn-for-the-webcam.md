# ADR 0033: iKawn Mirror replaces Decart for the webcam try-on

- Status: accepted (owner, 2026-12-09: "ok dùng ikawn cho webcam"). Supersedes the webcam part of ADR 0023
  (items 1-6); the photo and video part (FASHN, items 7-9) is unchanged.
- Context: B1 `UC33`, `6-1`; B5 `5-4`; B6 `4-3`; ADR 0014 (the consent text names every processor); owner-todo
  row 2. On 2026-12-09 the owner could no longer sign in or sign up at platform.decart.ai, so no Decart key
  exists and none can be made.

## Options compared (prices read 2026-12-09)

| Provider | Live, USD per second | A 20 s session | Minimum | Notes |
| --- | --- | --- | --- | --- |
| **iKawn Mirror-1** | 0.008 | 0.16 | 10 USD top-up; 300 free credits | server creates and ends sessions, browser SDK, LiveKit |
| Decart `lucy-vton-3.6` | 0.02 | 0.40 | none | account not reachable |
| Decart through fal.ai | 0.02 | 0.40 | not found | endpoint named only in a fal article, not verified |
| TryItOn (tryiton.now) | 0.033-0.10 (1 credit per 3 s) | 0.70-2.10 | 2.99 USD | a reseller: its live stream runs on Vidu with iKawn as fallback; terms are for personal, non-commercial use |

TryItOn was also looked at for photos: 0.10-0.30 USD per image, polling only, no video endpoint and no
top-plus-bottom in one photo call, so FASHN stays for UC12, UC13 and UC32.

## Decision

Webcam (UC33) runs on iKawn `mirror-1`, adapter `IkawnRealtimeProvider`, switch `REALTIME_PROVIDER=ikawn` with
`IKAWN_API_KEY` (unit price `ikawn:mirror-1` = 0.008 USD per second; `mirror-pro-1` = 0.016). The Decart adapter
and its switch stay in the code. `RealtimeTryOnProvider` (B6 4-3) is unchanged.

1. **Session.** `create_session` posts `{"capability": "tryon", "queue": false, "model": …}` to
   `POST /v1/sessions` with an `Idempotency-Key` (our own UUID) and retries 409 and 502-504 with the same key, as
   iKawn asks. `ref` is iKawn's session id. `queue: false` because an iKawn account streams one session at a time
   by default: a second shopper is refused at once (`REALTIME_PROVIDER_ERROR`) instead of waiting in a queue the
   page does not show.
2. **The browser gets iKawn's answer unchanged.** The SDK's `sessionProvider` must return the complete create
   response, so `provider_session` gains a field `session` holding it, next to the same fields as before
   (`provider`, `model`, `token` = the scoped `session_token`, `image_url`, `prompt`). The permanent key never
   leaves the server.
3. **The browser hands the garment to iKawn**, as with Decart: iKawn takes the reference image and the prompt only
   from the browser SDK (`referenceImage` as a Blob), not in the REST call. The server stores the picture in the
   private `tryon` bucket and presigns it for `max_seconds + 120` s; the browser downloads it and passes it on.
4. **The cut-off is the server's stop call, not a provider cap** (differs from ADR 0023 item 1). iKawn has no
   maximum duration at creation, but it has `POST /v1/sessions/{id}/end`, which `stop_session` calls (404 and 409
   count as already ended). A session ends by the page's timer and `/end`; a browser that never reports is stopped
   by the sweeper at `max_seconds` + 10 s grace + up to one sweep interval (15 s). The money at risk for a tampered
   client is therefore bounded by about 25 extra seconds, 0.20 USD, per session, and by the daily session limit.
   B1 6-1 ("chặn phiên quá 20 giây từ phía server") is met by the stop call.
5. **`used_seconds` asks iKawn, with the browser's figure as fallback.** `GET /v1/sessions/{id}` returns
   provisional usage, but the field names are not published. The adapter reads `used_seconds`, `usage_seconds`,
   `billable_seconds`, `active_seconds`, or `charged_credits / credits_per_second`, at the top level or under
   `usage`, rounded up; with none present it returns `None` and `WebcamService` charges what the browser reported,
   clamped to `0..max_seconds` (B5 5-4), as with Decart. The first real session shows which field exists; the list
   is then cut to that one.
6. **Web.** The SDK is an ES module served by iKawn (`https://api.ikawn.com/sdk/…`), not an npm package; it is
   loaded only when an iKawn session starts. It has no per-second event, so the page's timer starts at the first
   output frame and counts locally. The CSP gains `api.ikawn.com` (script and connect) and `*.livekit.cloud`.

## First real sessions (2026-12-10) and what they changed

Two full sessions on the local stack with the owner's key (Chrome with a fake camera):

7. **iKawn starts slowly: the first frame came 19 s and 24.5 s after the start** (allocation and queue, LiveKit
   handshake, garment upload, warm-up). Two limits tuned for Decart ended every session before it began:
   - the page waited 5 s for the first second (`FIRST_TICK_MS`); for iKawn it waits 60 s
     (`IKAWN_FIRST_TICK_MS`, `firstTickMs`);
   - the sweeper counted `max_seconds` + 10 s from the creation of the session. `RealtimeTryOnProvider` gains
     `startup_seconds` (default 0, iKawn 60), added to the sweeper's limit. This is an addition to B6 4-3. With
     it, the bound of item 4 becomes about 85 extra seconds, 0.68 USD, per abandoned session.
8. **The usage field is `usage_seconds`, a decimal string** (`"12.345"`); the adapter reads strings and tries
   that name first. The create answer also carries `rate_usd_per_second: "0.008"`, which matches the unit price.
9. **`queue: false` still answers `status: "queued"`, position 1**; the browser SDK polls until the stream is
   ready. A second create while the first session is still ending is refused with 429.
10. The garment picture on MinIO is readable from the page (CORS answers the web origin), and the CSP hosts of
    item 6 are the ones the session used (`api.ikawn.com`, `*.livekit.cloud`).

Not yet seen: a real person in front of the camera (the fake camera shows a test pattern), and a phone.

## Consequences

- **Consent text (ADR 0014).** The webcam paragraph names iKawn (iKawn Inc., USA) instead of Decart.
  `tryon.terms_version` keeps its default `2026-12`: no deployment has collected a consent yet. If one has by
  the time this ships, the Admin raises the version so customers accept the new text.
- **Privacy.** iKawn says live video is processed to deliver the try-on and never used for training; an account
  can turn off saving recordings (Settings → Privacy), which the owner does (owner-todo row 2). Retention of live
  frames with recording off is not stated in the docs.
- The adapter and the web client were written from the public docs and the SDK source (release
  `ffab24ae90968f8a`) and are covered by unit tests on mocked HTTP and a mocked SDK; the section above records
  what the real service then showed. Without a key, availability stays false and the development app uses the fake.
- iKawn refuses a start (402) below 20 seconds of balance; the budget setting `webcam.*` keeps counting in
  seconds, now at 0.008 USD each.
- The B9 provider benchmark row for the webcam is filled with iKawn, not Decart.
