# Plan: try-on providers, track P (rev 2, 2026-12-03, approved: ADR 0023)

Roadmap track P: "choose and benchmark try-on and webcam providers; start now, needed by C10". The owner
picked **Decart** for the webcam (UC33). This plan covers the Decart integration and recommends a provider for
the photo try-on (UC12, UC13, UC32). Design: B1 `UC33`, `5-5`, `6-1`; B5 `5-4`; B6 `4-3`, `5-5`; B4
`webcam-sessions`; B9 benchmark; ADR 0003 (on-model photos), ADR 0014 (consent text names processors).

Facts about the providers were read from their official documentation on 2026-12-03 (links in section 7).
Prices and limits change; re-check them before release.

## 1. What Decart offers, against what the design needs

| Design need | Decart (`lucy-vton-3.6`, "Lucy VTON") | Fit |
| --- | --- | --- |
| Browser streams straight to the provider (B6 4-3) | WebRTC, SDK `@decartai/sdk`: `client.realtime.connect(stream, {model, onRemoteStream, ...})` | yes |
| Server keeps the permanent key, browser gets something short-lived (B5 5-4 `provider_session`) | Client tokens `ek_…` minted with the permanent key `dct_…`: `client.tokens.create({expiresIn, allowedModels, allowedOrigins, constraints, metadata})` | yes |
| Block a session longer than 20 s from the server (B1 6-1) | `constraints.realtime.maxSessionDuration` on the token, min 10 s. Token expiry does not end a running session; there is no API to list or stop a running session | yes, by the cap, not by a stop call |
| Provider's own used-seconds figure (B5 5-4, "preferred when the adapter can get it") | None per session. Only `GET /v1/credits` (balance) and a dashboard. The browser SDK emits `generationTick {seconds}` | no: browser figure only |
| Reference image is the garment, 1 item or a set (UC32.1, `OutfitComposer`) | One `image` per `set()` call plus a `prompt`. Decart's own "Outfit Builder" example stacks top and bottom vertically into one image, which is what `OutfitComposer.compose` already produces | yes |
| Catalog has only on-model photos (ADR 0003) | Docs: "clean garment images work best, just the clothing item, no person"; an on-model photo should first go through an image-editing model to extract the garment | risk, see 3.2 |
| Cost: budget 250 s/system, 20 s/session | $0.02 per second of active generation at 720p (fast mode $0.04, not used). One session ≤ $0.40, the whole budget ≤ $5. New accounts get free credits, no minimum spend | yes |
| Privacy text (ADR 0014 pattern) | Retention and training use of frames are not stated in the API docs | owner must read Decart's privacy terms before release |

Network: the browser needs TCP 443 and UDP 7882/3478/19302 to `api.decart.ai`, `lk.decart.ai`, `*.lkc.decart.ai`
and Google's STUN; ~4 Mbps each way. Caddy is not involved (the media never touches our servers), but the web's
CSP (when C11 adds one) must allow `connect-src` to those hosts and `wss:`.

## 2. Design deviations recorded in ADR 0023 (owner approved all three on 2026-12-03; for item 3 the owner tested Decart with on-model photos by hand and they work, so no extractor)

1. **No provider stop call and no provider figure for used seconds.** `DecartRealtimeProvider.stop_session` is
   a no-op and `used_seconds` returns `None`; the 20 s cut-off is enforced by the token's `maxSessionDuration`,
   which the provider applies itself. B1 6-1 explicitly allows this ("token ngắn hạn … chặn phiên quá 20 giây từ
   phía server"). Consequence: the budget is charged from the browser's figure, clamped to `0..max_seconds`; a
   tampered client can under-report, but it can never make the provider generate more than `max_seconds`, so the
   money at risk per session stays ≤ 20 s × $0.02. The sweeper still charges abandoned sessions in full.
2. **`webcam.session_seconds` below 10 is raised to 10 for the provider cap** (Decart's minimum), while the
   browser timer and the charge keep the configured value. Range in B5 7-2 stays 5–60.
3. **Garment image preparation** if the quick check in 3.2 shows on-model photos are not enough: a new
   adapter `GarmentExtractor` (image-editing model) run once per (product, colour), cached in the private
   `tryon` bucket under `garments/{variant_color_key}.jpg`, reused by both webcam and photo try-on. This is an
   addition to B6 4-2/4-3, not a change of a class there. Decide after the check, not before.

## 3. Steps

### 3.1 Account and keys (owner)
- Create the Decart key at platform.decart.ai; put it in `ai_service/.env` as `DECART_API_KEY`. Keep the free
  credits for the check in 3.2; top up only when C10 is tested end to end.
- Read Decart's privacy terms; the consent text (`tryon.terms_version`) must name Decart as a processor of the
  camera stream, next to OpenAI (ADR 0014).

### 3.2 Quick quality check before any code (½ day, ≤ $2)
Using Decart's web playground or the `tryon-examples` repo, with three products of ours (a blouse, a skirt, a
dress) and one composed top+bottom sheet:
1. Send the on-model photo as the garment image with a "substitute" prompt (e.g. "Substitute the current top with
   the white blouse shown in the image"). Score 1–5 (B9 rubric: same garment, right colour and shape, stable when
   moving).
2. Send a garment-only image made from the same photo (any image-editing model, by hand for the check). Score it.
3. Decide 2.3: if (1) ≥ 4, no extractor; otherwise plan the extractor (its own adapter; candidates: Gemini image
   editing, which we already have a key for, or Decart's image models).
Record the scores in the B9 comparison table (owner's copy, since `docs/design` is read-only) and in the ADR.

### 3.3 ai_service: `DecartRealtimeProvider` (1 day)
- `adapters/decart_realtime.py`: `model_id = "decart:lucy-vton-3.6"`, httpx client with `x-api-key`.
  - `create_session(reference_image, max_seconds)`: upload the reference image to the private `tryon` bucket
    under `webcam/{session_id}.jpg` with a presigned GET URL valid for `max_seconds + 120` s (the browser, not
    our server, hands the garment to Decart with `set({image, prompt})`); mint a client token with
    `expiresIn = 120`, `allowedModels = ["lucy-vton-3.6"]`, `allowedOrigins = [web_origin]`,
    `constraints.realtime.maxSessionDuration = max(max_seconds, 10)`, `metadata = {session_id}`. Return
    `ProviderSession(ref=token id or session_id, client={"provider": "decart", "model": "lucy-vton-3.6",
    "token": ek, "expires_at": …, "image_url": presigned, "prompt": …})`.
  - `stop_session`: no-op (log at debug). `used_seconds`: `None`.
  - The prompt is built by a pure function `domain/webcam.py:garment_prompt(items)` from the category slot and
    colour ("Substitute the current top with the {colour} {category_en} shown in the image"; for a set, both
    sentences). 20–30 English words, per Decart's prompting guide.
  - Errors: 401/403 from Decart → `REALTIME_PROVIDER_ERROR` (reservation returned, as designed); a timeout too.
- `composition.create_realtime_provider`: `REALTIME_PROVIDER=decart` + `DECART_API_KEY` → the adapter; unset →
  `None` (availability false, as today). New `Settings` fields: `realtime_provider: Literal["", "decart"]`,
  `decart_api_key: SecretStr`, `decart_token_seconds: int = 120`.
- `CostRecorder`: unit price `decart:lucy-vton-3.6` = 0.02 USD per second, charged from the settled
  `used_seconds` (already how `end_session` records cost for the fake).
- Tests (unit, no network): token request body (cap, origins, models, metadata), the raised minimum of 10 s,
  presigned URL lifetime, error mapping, prompt builder; a `respx`-mocked Decart. One contract test against
  the real API is marked `external` and skipped without the key.

### 3.4 web: screen S22 with the Decart SDK (C10, 2 days)
- `pnpm add @decartai/sdk`. Component `components/tryon/webcam-screen.tsx`:
  1. `GET /ai/v1/webcam/availability` decides whether the button shows (product page, outfit card).
  2. Click → consent check (S20) → `POST /webcam/sessions` → `getUserMedia({video: {width, height,
     frameRate}})`; refusal → `POST …/end {used_seconds: 0}` and the photo try-on is offered (UC33 5a).
  3. `createDecartClient({apiKey: provider_session.token})` (static: one token, one connection; no refresh
     because a reconnect after the cap is not wanted), `realtime.connect(stream, {model, mirror: "auto",
     onRemoteStream, onError, onDisconnect})`, then `set({prompt, image: blob fetched from image_url})`.
  4. Timer from the first `generationTick`; `seconds` of the last tick is what `/end` reports. At
     `max_seconds` the page calls `disconnect()` itself; if the provider cuts first, `onDisconnect` ends the
     session the same way.
  5. Snapshot: draw the remote `<video>` to a canvas → JPEG → `POST …/snapshots` (goes to history, UC33.1).
  6. `pagehide`/`beforeunload`: `navigator.sendBeacon` to `/end` with the seconds so far; the sweeper covers
     the rest.
- Playwright: the SDK is mocked at module level (a fake `connect` that returns a `MediaStream` from a canvas);
  flows: refuse camera, run to the cap, snapshot, leave the page.

### 3.5 Operations
- `webcam.budget_seconds` 250 is ~$5; Admin raises it in settings (UC27). `GET /v1/credits` is polled by a
  small health check in the worker once an hour and logged, so an empty balance is seen before customers do.
- Rate limits of Decart (concurrent sessions per key) are not documented: the design's 1 session/customer/day
  and the system budget keep concurrency low; if `tokens.create` answers 429, map it to
  `WEBCAM_BUDGET_EXHAUSTED` (503) so the customer sees "hết lượt hôm nay" and the reservation is returned.

## 4. Photo try-on (UC12, UC13, UC32): recommendation

| | FASHN `tryon-v1.6` (stable) / `tryon-max` (preview) | Google Vertex `virtual-try-on-001` | Kling Kolors (via fal.ai) |
| --- | --- | --- | --- |
| Flow | async `POST /v1/run` + `/v1/status`, `webhook_url` (5 retries) | synchronous `:predict` | queue + webhook on fal |
| On-model garment photo | **yes**, `garment_photo_type: model` (ADR 0003 item 7) | not stated (docs show product shots) | not stated |
| Set in one run (BR20 / B1 6-1) | `category: auto` on a full-body shot "defaults to a full outfit swap" | `productImages[]`, max not stated | one garment |
| Price per image | $0.075 (1 credit); `tryon-max` 1–5 credits | ~$0.06 (third-party figure; official page not readable) | $0.07 |
| Latency (stated) | v1.6: 5 s / 8 s / 12–17 s by mode; max: 10–55 s | not stated | not stated |
| Video of the result (UC13) | **yes**, image-to-video 5 s = 1/3/6 credits (480p/720p/1080p) | no | no |
| Minimum / free | $7.50 minimum (100 credits), failed runs free; credits last 12 months | GCP billing account | prepaid fal credits |
| Retention / training | outputs 3 days on CDN, base64 inputs deleted at finish, no training without opt-in | not stated | not stated |
| Status | current | current | **deprecated** on fal |

**Recommendation: FASHN, `tryon-v1.6` first, `tryon-max` as the quality switch.** It is the only one of the
three that documents all four things the design depends on: an async job with a webhook (`TryOnProvider`
as designed, `supports_webhook = True`), on-model garment photos, a full-outfit swap for sets, and a video
endpoint so UC13 needs no second vendor. Price is in the same band as the others. One deviation to record in the
same ADR: FASHN does not sign webhooks, while B5 2-5 expects `INVALID_SIGNATURE`; `parse_callback` will check a
per-job secret that we put into the callback URL (`/ai/v1/webhooks/tryon?job=…&sig=HMAC(job_id)`), which gives
the same guarantee. Google's model is the fallback if FASHN's quality disappoints in the benchmark: it is
synchronous, so the worker would call it inline and `supports_webhook = False` (already handled by polling code).
Kling is dropped.

Benchmark (B9, after the owner tops up $7.50): 10 fixed person photos × 6 products (3 single, 3 sets), both
providers, two graders, p50/p95 latency and cost from the invoices; fill the B9 table in the ADR.

## 5. Cost of the whole track

| Item | Amount |
| --- | --- |
| Decart quick check (3.2) | free credits, else ≤ $2 |
| FASHN benchmark | $7.50 top-up (≈ 100 images; 60 used) |
| Decart budget at launch | $5 per 250 s, refilled by Admin |
| Monthly at thesis scale (5 photo jobs × 20 customers, 20 webcam sessions) | ≈ $7.50 + $8 |

## 6. Order of work
1. Owner: Decart key, privacy terms, FASHN top-up (money, so not done by the assistant).
2. 3.2 quick check → ADR 0023 (items of section 2, FASHN choice, webhook secret).
3. 3.3 Decart adapter (ai_service), with the fake kept for tests.
4. FASHN adapter (`adapters/fashn_tryon.py`: `submit_image` → `/v1/run` with `garment_photo_type: model`,
   `category: auto`; `submit_video` → image-to-video 5 s 480p; `fetch_result` → `/v1/status`; `parse_callback`
   with the URL secret), ≈ 1 day, plus the benchmark run.
5. C10 web screens S20–S23, with 3.4 for the webcam.

## 7. Sources (read 2026-12-03)
- Decart: <https://docs.platform.decart.ai/models/realtime/virtual-try-on>,
  <https://docs.platform.decart.ai/getting-started/client-tokens>,
  <https://docs.platform.decart.ai/getting-started/pricing>,
  <https://docs.platform.decart.ai/models/realtime/streaming-best-practices>,
  <https://docs.platform.decart.ai/integrations/network-requirements>,
  <https://docs.platform.decart.ai/examples/ecommerce-try-on>, <https://github.com/DecartAI/tryon-examples>
  (Outfit Builder example), <https://platform.decart.ai/models/lucy-vton>.
- FASHN: <https://docs.fashn.ai/api-reference/tryon-v1-6>, <https://docs.fashn.ai/api-reference/tryon-max>,
  <https://docs.fashn.ai/api-overview/webhooks>, <https://docs.fashn.ai/api-overview/data-retention-privacy>,
  <https://help.fashn.ai/plans-and-pricing/api-pricing>.
- Google: <https://docs.cloud.google.com/vertex-ai/generative-ai/docs/image/generate-virtual-try-on-images>.
- Kling on fal: <https://fal.ai/models/fal-ai/kling/v1-5/kolors-virtual-try-on/api> (marked deprecated).
