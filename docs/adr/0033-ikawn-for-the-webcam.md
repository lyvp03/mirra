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

## The wait before the first frame (2026-12-10)

The owner asked for a shorter start and for no black box while the customer waits. Most of the 19 to 25 seconds
is iKawn's own allocation and warm-up, which the app cannot remove; what it can do:

11. **`GET /tryon/webcam/availability` also returns `provider`** (`"ikawn"`, `"decart"` or `"fake"`, the part of
    `model_id` before the colon). This is an addition to B5 5-4. The page needs it before a session exists, for
    the two items below.
12. **The page fetches iKawn's SDK as soon as the dialog knows the provider**, not at the click on Start, so the
    download (about 3 s on the first visit) no longer sits inside the wait.
13. **While the session opens the box shows the customer's own camera**, with a notice (`tryon.webcam.warmingUp`:
    the usual 15 to 20 seconds, and that the wait is not counted) and a progress bar. The notice is true because
    the page counts seconds from the first output frame (item 6) and the server charges iKawn's own figure
    (item 5). Other providers keep the short "connecting" notice.

14. **The seconds count from the first frame on screen, not from the open stream.** The SDK's `onRemoteStream`
    fires when the output track is subscribed, which is before iKawn sends a picture. The owner's own session
    showed the camera, then a black box while the 20 seconds ran out; a traced session showed the same gap,
    under a second there. The page now keeps the camera in the box and shows the try-on stream only once its
    `<video>` reports a frame (`loadeddata`), and the connector starts its ticker then. A stream that never gets a
    picture is not counted: the 60 s limit of item 7 ends it with zero seconds and an error. Why the owner's
    session got no picture at all is not known yet (a traced session in the same Chrome, with a model photo as
    the camera, showed the try-on from the first frame).

15. **What the owner saw in a first session with a real camera: a small picture, and a person who did not look
    like them.** Three changes, the first two from iKawn's own documentation (read 2026-12-10):
    - **No prompt of ours.** "For ordinary try-on, provide one garment reference and leave the prompt blank"; a
      custom prompt replaces iKawn's default, which is the one that says to preserve the person, face, hair,
      skin, body, pose, lighting and background. The adapter now hands the browser an empty prompt (this replaces
      the prompt of item 3; Decart still gets it).
    - **The camera is asked for 1280 × 720 at 24 frames a second, front facing** (wishes, not requirements): the
      output is always 1280 × 720, so a 4:3 camera came back padded, and a larger face is easier to keep.
    - **Both pictures fill the box** (`object-cover`) instead of being fitted into it: a landscape stream fitted
      into the portrait box was a small strip. The box shows the middle of the frame; a snapshot keeps the whole
      frame.

    Checked with two traced sessions (a model photo as a 1280 × 720 camera, Fleur Top as the garment). Before
    these changes the output showed another person: the hair, face and pose of the model in the garment photo.
    With them it keeps the pose, the framing, the hair parting and the direction of the look of the camera
    picture, and changes the top only; the face is close but smoothed.

    Still open: the reference picture is the catalogue photo of a model wearing the garment, while iKawn asks for
    a garment picture with "unrelated people" cropped out. In the second session the page was given that photo
    cropped to the garment (no head): the hair kept the length of the camera picture instead of growing towards
    the model's. The gain is small next to the two changes above, so the crop is not built yet; it needs the
    pose landmarks of the catalogue photo.

16. **A camera that shows nothing does not get a session.** The owner's black sessions had one cause outside the
    code: the browser's default camera was a virtual camera (DroidCam) whose phone app was not running. It opens
    without an error and sends black frames (measured: mean brightness 1 of 255, against 133 for the built-in
    camera of the same laptop); iKawn was paid to dress a black picture. The page now looks at the camera
    before it opens a session (`lib/tryon/camera.ts`): a few frames, the brightest of them against a limit of 10.
    A dark default camera is let go and the device's other cameras are tried in turn; when none shows a picture
    the box says so (`tryon.webcam.noPicture`) with a retry button, and no session is opened, so nothing is
    charged and no session of the day is used. A camera that cannot be measured is taken as it is. This adds a
    state to S22 that the B8 mock-up does not have.

17. **A camera that goes away ends the session (2026-12-14).** On the owner's laptop the built-in camera passed
    the check of item 16 and was dropped by Windows a few seconds later (`pnputil` showed it going from Started
    to Disconnected and back every 10 to 15 seconds). The session would have gone on: iKawn keeps the room open
    and counts its time on a camera that sends nothing. The page now listens to the `ended` event of the camera
    track, which the browser raises when the device goes away and not when the page itself stops the camera.
    Before the first second on screen the session is ended with zero seconds and is not tried a second time,
    since there is no camera left to try with; after it, the session ends as any other and the seconds shown
    are charged. The box says the camera was disconnected (`tryon.webcam.cameraLost`) with a retry button, also
    when the connect that the loss broke fails afterwards. Like item 16, this is a state of S22 that the B8
    mock-up does not have.

18. **No camera is not a refusal (2026-12-18).** Every failure to open a camera was shown as "Mirra may not use
    your camera", with the photo try-on as the only way on. On the owner's laptop the permission was given and
    Chrome listed no camera at all ("Camera (0)"), since Windows had dropped both of them. Only
    `NotAllowedError` and `SecurityError` now say that; the rest (no camera, or one held by another program) has
    its own text (`tryon.webcam.noCamera`), a retry button and the photo try-on.

Not done: creating the iKawn session when the dialog opens, before the click. It would hide a further 6 to 8
seconds, but it reverses the order of the plan (camera permission first, then the session) and every dialog that
is opened and closed without a start would hold a paid slot until the sweeper ends it.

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
