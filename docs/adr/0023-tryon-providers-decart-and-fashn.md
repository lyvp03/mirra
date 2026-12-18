# ADR 0023: Decart for the webcam, FASHN for photo and video try-on

- Status: accepted (owner, 2026-12-03). Closes roadmap track P; plan `docs/plans/track-p-providers.md`.
- Context: B1 `UC33`, `6-1`; B5 `2-5`, `5-4`; B6 `4-2`, `4-3`, `5-5`; B9 provider benchmark; ADR 0003 (on-model
  photos are the try-on reference), ADR 0014 (the consent text names every processor).

## Decision

### Webcam (UC33): Decart `lucy-vton-3.6`, adapter `DecartRealtimeProvider`

1. **The 20 s cut-off is enforced by the provider, not by a stop call.** Decart has no API to list or stop a
   running session; the client token carries `constraints.realtime.maxSessionDuration`, which Decart applies
   itself. `stop_session` is therefore a no-op and the sweeper's call to it changes nothing on the provider's
   side. B1 6-1 allows this form ("token ngắn hạn … chặn phiên quá 20 giây từ phía server").
2. **`used_seconds` comes from the browser.** Decart reports no per-session usage (only the account balance), so
   `used_seconds()` returns `None` and `WebcamService.end_session` charges the figure the browser reports from the
   SDK's `generationTick`, clamped to `0..max_seconds` as B5 5-4 already says. A tampered client can under-report
   the charge to our budget, but cannot make the provider generate longer than `max_seconds`; the money at risk per
   session is bounded by `max_seconds × $0.02`.
3. **Provider cap of at least 10 s.** Decart's minimum for `maxSessionDuration` is 10 s. A `webcam.session_seconds`
   below 10 (B5 7-2 allows 5–60) is sent to Decart as 10; the browser timer, the reservation and the charge keep the
   configured value.
4. **The garment image is the on-model product photo as is.** The owner tested Decart with our catalog photos
   (models wearing the item, ADR 0003) and the result was acceptable, so there is no garment-extraction step. For a
   set, `OutfitComposer` stacks top and bottom as before; that is also what Decart's own outfit example does. The
   prompt is built from category and colour by a pure function and sent along with the image.
5. **The browser hands the garment to Decart.** `provider_session` carries the client token, the model name, the
   prompt and a presigned URL of the reference image in the private `tryon` bucket (valid `max_seconds + 120` s);
   the browser calls `set({prompt, image})`. This matches B1 5-5 ("Kết nối WebRTC, gửi ảnh tham chiếu") and keeps
   the permanent key on the server.
6. Switch: `REALTIME_PROVIDER=decart` with `DECART_API_KEY`; unset, availability stays false as today. Unit price
   `decart:lucy-vton-3.6` = 0.02 USD per second.

### Photo and video (UC12, UC13, UC32): FASHN `tryon-v1.6`, adapter `FashnTryOnProvider`

7. **FASHN is chosen** over Google `virtual-try-on-001` (synchronous, no video, needs a GCP project) and Kling
   Kolors (deprecated on fal.ai). It is the only candidate that documents all four things the design depends on:
   an asynchronous job with a webhook (`TryOnProvider` as designed, `supports_webhook = True`), on-model garment
   photos (`garment_photo_type: model`, ADR 0003 item 7), a full-outfit swap for set images (`category: auto`, BR20)
   and an image-to-video endpoint for UC13 (5 s, 480p, 1 credit), so one vendor covers UC12, UC13 and UC32.
   Price 0.075 USD per image or video, failed runs free.
8. **Webhook authenticity by a per-job secret in the callback URL.** FASHN does not sign its webhooks, while B5 2-5
   expects `INVALID_SIGNATURE`. `submit_image`/`submit_video` append a nonce and `HMAC-SHA256(secret, nonce)` to the
   callback URL; `parse_callback` verifies them in constant time and refuses anything else with `INVALID_SIGNATURE`.
   To get at the query string, `TryOnProvider.parse_callback` gains an optional `query` mapping (default `None`,
   the fake is unchanged) and the webhook route passes the request's query parameters. This is an addition to B6
   4-2, not a change of behaviour for providers that sign.
9. Switch: `TRYON_PROVIDER=fashn` with `FASHN_API_KEY` and `FASHN_WEBHOOK_SECRET` (start refused without the
   secret). Unit prices `fashn:tryon-v1.6` = 0.075 USD per image and per video.

### Benchmark

10. The B9 benchmark table is filled after the owner tops up FASHN (7.50 USD minimum) and creates the Decart key;
    the quick check with Decart was done by the owner by hand. Until then both adapters are covered by unit tests
    against mocked HTTP and by the fakes.

## Interface additions made while implementing (same day)

- `RealtimeTryOnProvider.create_session(reference_image, max_seconds, *, prompt="")`: the prompt is built by the
  pure `garment_prompt` in `domain/webcam.py` from the slot and colour of the item(s) and travels in
  `provider_session.prompt`.
- `TryOnProvider.parse_callback(body, headers, query=None)` and a new non-abstract `resolve(result)`: FASHN
  delivers the result as a CDN URL, so `ProviderResult` gains `media_url` and the service downloads it (30 MiB cap)
  for the job it knows. The webhook route forwards its query string.
- `create_realtime_provider(settings, storage)`: the Decart adapter stores the reference image behind a presigned
  URL. The token path is `DECART_TOKENS_PATH` (default `/v1/tokens`) until confirmed against the SDK.
- Unit prices live in `AI_UNIT_PRICES` with defaults `fashn:tryon-v1.6` 0.075 per image or 5 s video and
  `decart:lucy-vton-3.6` 0.02 per second.

## Consequences

- The consent text (`tryon.terms_version`) must name Decart (camera stream) and FASHN (photos, results kept up
  to three days on their CDN) next to OpenAI before release; Decart's API docs say nothing about retention of
  frames, so the owner reads Decart's privacy terms first.
- The web (C10, S22) needs `@decartai/sdk`, `getUserMedia`, a timer fed by `generationTick`, and `/end` reported
  with `sendBeacon` on `pagehide`; the CSP of C11 must allow `wss:` and Decart's media hosts.
- Operations: a webcam session costs up to 0.40 USD; the system budget of 250 s is about 5 USD and Admin raises it
  in settings. The worker logs Decart's `GET /v1/credits` balance hourly so an empty balance is seen first by us.
- Decart's token endpoint path was taken from the SDK's behaviour, not from a REST reference; it is configurable
  (`DECART_BASE_URL`) and must be confirmed on the first real call.

## Findings after the decision

- 2026-12-05: the token path is `/v1/client/tokens` (read in `@decartai/sdk` 0.2.14, `dist/tokens/client.js`), not the
  guessed `/v1/tokens`; the default of `DECART_TOKENS_PATH` follows. Request body and answer fields matched the adapter.
- 2026-12-18: item 7's `garment_photo_type` is now `auto`. The catalogue got garment-only pictures for the try-on
  (ADR 0003, addition of the same day) next to its on-model photos; FASHN's reference says `model` raises `PoseError`
  when the garment picture shows no body, and `auto` detects the kind. Not yet run against the real FASHN.
