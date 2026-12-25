# ADR 0040: a self-hosted webcam provider: WearAct-480p on Modal

- Status: **accepted** (owner, 2026-12-19: chose the direction, the cold-start options B + C + D and dropped
  the comparison phase; reviewed and approved this record the same day).
- Context: B1 `UC33`, `6-1`; B5 `5-4`; B6 `4-3`; ADR 0014 (consent names every processor), 0023, 0033;
  plans `webcam-selfhost-local.md`, `webcam-modal-live.md`.

## Context

The owner wants the webcam try-on to run on a model Mirra hosts itself. Measured on 2026-12-19 with the open
WearAct-480p (Taobao/Tmall, distilled from Wan2.2-TI2V-5B) on the same 61-frame clip:

| Where | Setup | Steady fps | Per 8-frame chunk |
| --- | --- | --- | --- |
| Owner's RTX 4060 8 GB | own FP8 W8A8, 10 blocks in host memory, TAE decoder, 672×384 | 3.5 | 2.3 s |
| Modal L40S | bf16, TAE decoder, 832×480 | 15.6 | 0.5 s |
| Modal H100 | bf16, TAE decoder, 832×480 | 31–32 after warm-up | 0.25 s |

Only the H100 is real time. The owner's Modal workspace has the Starter plan's 30 USD of monthly credit
(about 7 H100 hours at about 4.3 USD an hour), so the GPU must run only while someone tries clothes on.

## Decision

1. **A third realtime provider, `selfhost`**, next to `ikawn` (ADR 0033) and `decart` (ADR 0023):
   `SelfhostRealtimeProvider` implements `RealtimeTryOnProvider` (B6 4-3) unchanged. Switch
   `REALTIME_PROVIDER=selfhost` with `SELFHOST_TRYON_URL` and `SELFHOST_TRYON_KEY`; `model_id =
   "selfhost:wearact-h100"`, priced per second at the H100 rate; `startup_seconds = 90`. iKawn stays the
   default; switching back needs no deployment.
2. **A new service `tryon_gpu/`** (FastAPI) runs the model behind a small protocol:
   `POST /v1/warm`, `POST /v1/sessions` (service key; garment image, category, `max_seconds`) answering
   `{id, token, ws_url}`, `WS /v1/stream?token=` (JPEG frames both ways), `POST /v1/sessions/{id}/end`,
   `GET /v1/sessions/{id}` (`used_seconds`, the figure charged). Backends: `fake` (tests, no GPU) and
   `wearact` (WearAct's own `WanRuntime` / `WanV2VStreamingSession`, unmodified).
3. **It runs on Modal** as app `mirra-wearact-live`: one H100, `min_containers=0`, `max_containers=1`,
   `scaledown_window=60` s. One GPU serves one session; a second shopper gets 409, which the adapter turns into
   `REALTIME_PROVIDER_ERROR` (as iKawn's `queue: false`).
4. **The server cuts sessions off itself** (B1 6-1): `max_seconds` from the first returned frame, 5 s
   without input frames, 30 s without a WebSocket after the session was opened.
5. **Cold start: B + C + D** (owner's choice). B: Modal memory / GPU snapshots if they prove stable
   (measured in phase 2 and dropped: no restore after two cold starts, and 2.4 fps after the snapshot). C: the
   page warms the GPU when the webcam dialog opens: **`POST /ai/v1/webcam/warm` is an addition to B5 5-4**
   (204; nothing happens unless the provider is `selfhost`; at most one warm-up per user every 2 minutes). It
   opens no session and reserves nothing, so it does not reverse the order ADR 0033 kept (a paid session only
   after Start); an abandoned dialog costs about 1.5–2 GPU minutes. D: a demo mode (`warm --minutes N`, `cold`)
   for the defence.
6. **The browser streams to Modal directly** (`wss://…modal.run`) with a per-session HMAC token that expires
   at `max_seconds + 120` s; the service key never leaves ai-service. The CSP gains the Modal origin.

## Consequences

- **Consent (ADR 0014).** The webcam video goes to Modal Inc. (USA) while `selfhost` is on, so the webcam
  paragraph names Modal for that provider. The web carries terms version `2026-12-modal` (2026-12 with
  that paragraph); moving `tryon.terms_version` to it when switching to `selfhost`, so that customers
  accept again, is the owner's call.
- **Licence.** WearAct-480p's weights are CC BY-NC-ND 4.0: non-commercial use only, which a thesis is; a
  shop in production could not use them. The WearAct code is used unmodified.
- **Cost.** About 0.15 USD for an isolated session (cold start, 20 s, 60 s until the container stops); planned
  total for development and the defence about 4–6 USD of the 30 USD.
- **Latency, measured (phase 2, `docs/evidence/webcam-modal-phase2.md`).** With the browser sending 20 fps
  (one H100 keeps up with 20, not 24), frame-to-frame latency from Vietnam is 0.84 s median and 1.02 s
  p90 on a warm machine; a cold start takes 76–86 s; a session opens in about 1 s once warm.
- The owner's RTX 4060 cannot run it in real time; the local FP8 runner (`scripts/wearact_lowmem.py`) stays a
  benchmark tool.

## Implementation notes (phase 3, 2026-12-20)

- **Interface.** `RealtimeTryOnProvider` gains `warm()`, a no-op by default; only
  `SelfhostRealtimeProvider` does anything. `create_session(reference_image, max_seconds, *, prompt)`
  is unchanged (B6 4-3 with ADR 0023's `prompt`).
- **Garment kind.** tryon_gpu picks its WearAct prompt by kind (`tops`, `bottoms`, `one-pieces`, `set`
  for a composed top and bottoms). The adapter reads the kind back from `garment_prompt` with the pure
  `domain.webcam.prompt_slots`, which uses the same word table, so the interface carries no new field.
- **Warm-up.** `POST /ai/v1/webcam/warm` answers 204 at once and calls the provider in the background;
  per customer at most once every 2 minutes (in memory: one ai-service process), only when the customer
  could open a session. The web calls it once per opening of the webcam box when `availability.provider`
  is `selfhost`.
- **Browser.** `provider_session` carries `ws_url`, `fps` (SELFHOST_TRYON_FPS, default 30), `width` and
  `height`; `connectSelfhost` sends cover-cropped JPEG frames, skips frames while more than 512 kB wait
  in the socket, plays returned chunks evenly from a queue of at most 16 frames, and counts the seconds
  from the first frame on screen. The page waits up to 20 s for that frame once the session is open.
- **Price.** `selfhost:wearact-h100` at 0.0012 USD per session second; cold starts and idle minutes are
  not in the cost records (they show in Modal's billing).

## Implementation notes (TAE decoder and the browser run, 2026-12-20)

- **30 fps with TAEHV.** `TRYON_GPU_DECODER=tae` (the default) replaces `decode_to_pixel` and
  `clear_cache` on the loaded Wan VAE with TAEHV's streaming decoder (`taew2_2.pth`, fp16;
  `tryon_gpu/backends/tae.py`); WearAct's files stay unmodified and the encoder stays Wan's. Same frames
  per latent as Wan, 38.5 dB PSNR against Wan's decode. On the H100 the browser's 30 fps come back at
  30.5 fps with 0.62 s median and 0.81 s p90 latency, better than Wan's decoder at 20 fps; upload is
  about 4.4 Mbps. `TRYON_GPU_DECODER=wan` with `SELFHOST_TRYON_FPS=20` stays available
  (`docs/evidence/webcam-modal-tae.md`).
- **Session open timeout** (raised later, see the next section). The page waits up to 130 s for `POST /webcam/sessions`, longer than
  ai-service's 120 s for tryon_gpu; with the former 15 s a cold start left the session open and unused
  and spent the customer's day.
- **Product photos inside containers.** ai-service reads a product's `tryon_image_url` from
  MINIO_ENDPOINT when the URL names MINIO_PUBLIC_ENDPOINT (127.0.0.1 in the local compose stack).
- **Verified end to end** in Chrome with a fake camera on the Mirra page: open, stream, snapshot, end,
  at 20 fps (Wan) and 30 fps (TAE); a second session while one runs is refused (409).

## Implementation notes (first run with the owner's webcam, 2026-12-20)

- **A cold start can take 160 s.** On the first start of a fresh deployment Modal's log shows 152 s to
  load and warm the model (101 s of it reading the weights), twice the 76 to 86 s of phase 2. ai-service
  gave up after 120 s, 37 s before the GPU was ready, and the customer read "Chưa mở được webcam".
- ai-service now waits 240 s for `POST /v1/sessions`, the page 250 s, and the sweeper counts
  `startup_seconds = 270`. A request that waits over 150 s is answered by Modal with a 303 to its result,
  so the adapter follows redirects for this call. The box says "tới ba phút".
- For the defence the demo mode of item 5 (option D) matters more than before: start the GPU and see it ready
  before anyone opens the box.
- **The picture ran 4 to 6 s late in the first session** (0.7 s in the second): frames came back at 9 fps for
  the first seconds and about 150 piled up on the way. `connectSelfhost` now skips camera frames while
  24 are still out (`SELFHOST_MAX_IN_FLIGHT`). With the fake backend behind a simulated slow start the worst 3 s
  went from 3.2 s to 1.8 s late, and the steady delay stayed the same; not yet repeated on the H100.

## Implementation notes (the webcam answered 404, and a shorter cold start, 2026-12-25)

- **The demo switch undeployed the app.** `scripts/webcam_gpu.py` stopped the GPU with `modal app stop`,
  which permanently stops a deployed app. From its run on 2026-12-20 Modal answered 404 (`modal-http:
  invalid function call`) to every warm-up and session, and every customer read "Chưa mở được webcam" after
  Start; ai-service's warning for the failed warm-up went unseen. The switch now stops the app's containers
  (`modal container stop --graceful`) and keeps the deployment, and `status` says whether the app is deployed.
  Stopping a container drops a session that is streaming on it, so option D's window should end after the
  demo, not during it.
- **Prompt cache.** WearAct builds its 11 GB UMT5-XXL text encoder in fp32 on the CPU at every cold start, for
  the five prompts the runtime ever encodes (four garment kinds and the warm-up's). `modal run
  tryon_gpu/modal_app.py::cache_prompts` encodes them once with WearAct's own encoder on the H100 and keeps
  them in the volume (`/data/cache/prompt-embeds.pt`); `load` hands the pipeline a stand-in through the
  `text_encoder` argument it already takes (WearAct's files stay unmodified). Without the file, or after a
  prompt changed, the real encoder loads as before, and the log says which path ran.
- **Measured on the H100** (same client, clip and garment, from Vietnam):

  | Path | Build the pipeline | Loaded and warmed | First request to ready |
  | --- | --- | --- | --- |
  | WearAct's T5 | 45 s | 67.9 s | 72 s, 77 s |
  | Prompt cache | 1 s | 22.8 s | 28 s, 26 s |

- **Streaming varies more between runs than between the two paths.** Second sessions ran at 19.6 to 32.5 fps
  with 0.71 to 2.65 s median latency on either path; the best run (the cache, twice 32-36 fps at 0.71-0.73 s)
  matches the TAE figures of 2026-12-20, and the try-on frames show the same garment edit. The first session
  after a cold start is sometimes poor (11 fps and 6.5 s once; a dropped WebSocket once, on the T5 path),
  which is still open.
- With the GPU warm a customer sees the camera at once and the try-on about 3 s after Start (session 1.4 to
  1.7 s, first frame 1.4 to 1.9 s); cold, about 30 s more. Keeping it warm costs about 4.3 USD an hour, so the
  window of option D stays for the defence.
- **The box names no duration any more.** It said "tới ba phút" for the 160 s start of 2026-12-20; now it says
  only "vui lòng đợi", and its progress bar runs 60 s instead of 180 s.
- **The camera gave 24 of the 30 frames a second.** `CAMERA` (`lib/tryon/camera.ts`) opens the webcam at
  24 fps at most, a limit from the iKawn provider, so at the selfhost rate of 30 every fifth frame sent
  repeated the one before it. `connectSelfhost` now asks the camera track for the session's rate while the
  socket opens (`applyConstraints`, same camera and size); a camera that cannot keep it stays as it was.
  Past 30 fps the limits are the webcam (most laptop cameras give 30 at most) and one H100 (31-32 fps at
  832×480, see Context).

## Implementation notes (an unstable first test, a dark box and a WebSocket on the wrong container, 2026-12-25)

A manual test on the local shop felt unstable ("sometimes slow, sometimes fast"), and its last session ended
on a black box. Modal's logs, the `ai.webcam_sessions` rows and a probe that streams a clip through
ai-service gave four separate causes.

- **Cold starts.** With `scaledown_window=60`, any test more than a minute after the last one waits for a cold
  container: `POST /v1/sessions` took 10.6-24 s cold against 0.3-0.6 s warm. This is the known cost of
  `min_containers=0`; nothing changed here.
- **A WebSocket on another container.** At 16:14:27 an idle container answered `POST /v1/sessions` in 353 ms
  while Modal was stopping it; a new container booted at 16:14:35 and got the WebSocket, which it refused
  (4409) because sessions lived only in the opener's memory. Now `POST /v1/sessions` saves what another
  container needs (category, seconds, garment, token expiry; plain builtins) in the Modal Dict
  `mirra-wearact-sessions` before it answers (`tryon_gpu/handover.py`). A container that gets a WebSocket for
  a session it does not know takes the record with one `pop`, so at most one container adopts it, and serves
  it under the same id, so ai-service's later `GET` and `/end` find it there. Connect and `/end` drop the
  copy; every Dict call is capped at 5 s and best effort, and an unreachable Dict only brings back the old
  behaviour. While two containers overlap, a `GET` that reaches the opener still sees its own view; that window
  is seconds long.
- **The page gave the socket 20 s.** A WebSocket routed to a booting container opens only after the cold
  start, so the page's first-tick limit gave up on a session that would have worked and opened a second one.
  For selfhost the page now waits up to `SELFHOST_CONNECT_MS` (120 s, inside the token's
  `max_seconds + 120`) for the socket, then 20 s for the first frame. A connect that opens after its attempt
  was given up is stopped and never paints or ticks over the retry.
- **The black box was the ended phase.** Once a session ended the box hid both videos and showed its dark
  background, which read as a dead camera. `finish()` now copies the frame on screen to a JPEG data URL
  (never sent) and the box keeps it under the "ended" message.
- **A skirt cannot appear on a seated shopper.** A desk crop of a clip (face and shoulders only) came back
  unchanged with a skirt and dressed with a top; the full clip showed the skirt. The box now asks the shopper
  to stand 1.5-2 m back when a garment is a `BOTTOM` or `ONE_PIECE` (core's `categories.slot`, passed from
  `ShopFrame` through the try-on context; no hint when the categories could not be read).
- **Still open:** at about 15:59:18 a container stopped mid-stream with no traceback in the app's logs; the
  page charged the 8 s it had seen. Modal's dashboard is the next place to look if it happens again.
- Checked after the deploy: a cold session through ai-service opened in 28.3 s, returned 237 frames with none
  dark, was charged the 12 s the GPU reported, and left the Dict empty.

## Implementation notes (a set that dressed one garment only, 2026-12-25)

One garment worked; a set (an off-the-shoulder top and shorts) showed the shorts first, the top later or never, and
kept the sleeves the shopper was wearing. The same happened on the H100 with recorded clips
(`docs/evidence/webcam-set.md`).

- **Cause.** WearAct gets one picture (the top above the bottoms) and was told only to replace "top and trousers or
  skirt" with "the garments". None of its 291 benchmark tasks shows two separate garments, and it often dressed
  one of them. Its first chunk stays pinned in the KV cache, so what that chunk leaves out mostly stays out.
- **Decision.** The picture and the provider interface stay as they are; the prompt names both garments and says what
  the top leaves bare. On the same ten clip and set pairs, the former prompt dressed both garments in 4 and the new one
  in 10, at the same speed (42.5 and 42.4 fps offline, first frame after 0.61 and 0.63 s).
- **Names.** Seven kinds of top and six of bottoms (`GARMENT_KINDS` in ai-service's `domain/webcam.py`, `TOPS` and
  `BOTTOMS` in `tryon_gpu/prompts.py`; a test keeps them equal). They tell which parts of the body a garment leaves
  bare and no more. Finer names went wrong: four tops with straps read as strapless.
- **Where a name comes from.** Core's variants carry only the English product name (B5 4-2). ai-service reads the kind
  from the Vietnamese name and the first sentence of the description in its own `ai.search_documents`, so the
  contract with core does not change. All 107 tops and bottoms of the shop get the kind their picture shows.
- **On the wire.** `garment_prompt` names the kinds, the adapter reads them back (`prompt_kinds`) and sends the form
  fields `top` and `bottom`. Both are optional: an older server ignores them, and without both, or with a name it does
  not know, the server uses the former `set` prompt. ai-service logs a warning when a product's text tells no kind.
- **More cached prompts.** There are 46 prompts instead of 4, 197 MB of embeddings instead of 21. Run `cache_prompts`
  before `modal deploy`: the running version still finds its own prompts in the new file, and without the new file a
  cold start builds the 11 GB text encoder again.
- **Rejected.** Garments side by side in the picture (kept the old trousers under long ones). Two reference pictures
  (the best detail, all six sets on the one clip tried, but it changes B6 4-3; the next thing to try if details matter).
  A first chunk dressed in two passes (as reliable, first frame after 1.1 s, needs our own copy of WearAct's session
  loop). Every chunk in two passes (about half the speed, and wrong for a shopper close to the camera).
- **Deployed the same evening.** `cache_prompts` took 59 s and the next cold start 29.6 s (28.3 s before), so the
  larger cache does not show. Six sets went through the shop's API, chosen to cover the words the offline runs had
  not ("mini", "midi" and "maxi skirt", the bare-shouldered kind, "short-sleeved top"): all six showed both garments
  from the first frame, and short skirts no longer came out long. Small details still differ: thin straps came out wide
  on one top, and one set kept a trace around the neck.
- **Still open.** The clips were 1 to 7 s long. Nobody has judged a set for a whole 20 s session in front of a real
  camera yet.

## Implementation notes (customers see themselves as in a mirror, 2026-12-25)

The box showed the picture as the camera sees it, so a customer who leaned to one side saw themselves lean to the
other. A camera that faces the customer is now mirrored, for `selfhost` only (owner's choice): iKawn and Decart keep both
the preview and the try-on the way round the camera sees.

- **The frames are mirrored before they are sent.** `canvasGrabber` already drew each camera frame on a canvas, so this
  is one transform on that canvas and no extra step. The GPU draws the garment on the mirrored picture, and the garment
  keeps the sides and the print of its product photo.
- **Why not on the page alone.** Turning the finished picture around with CSS would turn the garment around too. Of the
  shop's garments 4 carry a print or an embroidered logo and 10 have two different sides (one shoulder, a slanted hem).
  The snapshot and the still are copied from the stream, so they would also come out the other way round from the screen.
  Decart's SDK does the same as we do (its `mirror` option flips the input stream).
- **The preview** of the camera has no garment on it, so the page turns it around with CSS.
- **Which cameras.** Every camera except one that reports `facingMode: "environment"`: a phone's rear camera, which opens
  only when the front one shows nothing. Laptop webcams often report no direction and count as facing the customer.
- **Checked** in Chrome with a fake camera that sees red on its left and blue on its right and a stand-in for the GPU that
  returns the frames it gets (`web/e2e/tryon-webcam.spec.ts`, desktop and 390 px): the preview, the try-on and the still
  show blue on the left. The same test failed on the code before the change. No mirrored person has gone through the H100
  yet.
