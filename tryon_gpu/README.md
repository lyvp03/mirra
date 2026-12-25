# tryon_gpu

The self-hosted webcam try-on (WearAct-480p) behind a small session protocol, run on Modal
(ADR 0040, `docs/plans/webcam-modal-live.md`). ai-service's `SelfhostRealtimeProvider` is its only
caller with the service key; the browser only ever holds a per-session token.

## Protocol

| Call | Auth | Answer |
|---|---|---|
| `GET /health` | none | `{status, backend, loaded}` |
| `POST /v1/warm` | `X-Service-Key` | 202; loads the model in the background, opens nothing |
| `POST /v1/sessions` (multipart `garment`, `category` = tops / bottoms / one-pieces / set, `max_seconds` 1..60) | `X-Service-Key` | 201 `{id, token, expires_at, ws_url}`; waits for the model when cold; 409 `BUSY` while another session holds the GPU |
| `GET /v1/sessions/{id}` | `X-Service-Key` | `{id, category, max_seconds, used_seconds, connected, ended, end_reason}` |
| `POST /v1/sessions/{id}/end` | `X-Service-Key` | the same; idempotent |
| `WS /v1/stream?token=…` | the token | binary JPEG frames both ways |

For a `set` the caller also sends `top` and `bottom`, the names of its two garments as in
`src/tryon_gpu/prompts.py` (`TOPS`, `BOTTOMS`; for example `off-the-shoulder top` and `shorts`). The session
then uses the prompt that names both, and `category` in the answers reads `set: off-the-shoulder top + shorts`.
Without them, or with a name the server does not know, it uses the general `set` prompt, which often
dresses the person in only one of the two garments (ADR 0040, notes of 2026-12-25).

On the WebSocket the browser sends camera frames as binary JPEG (832×480) and may send the text
`{"type":"end"}`. The server answers dressed frames as binary JPEG, in chunks (5 frames, then 8), and at the
end a text `{"type":"ended","reason":…,"used_seconds":…}` before closing.

| End reason | Close code |
|---|---|
| `time_up` (`max_seconds` after the first returned frame) | 1000 |
| `ended_by_client`, `ended_by_service` | 1000 |
| `idle` (5 s without a frame) | 4408 |
| `frame_too_large` | 1009 |
| `error` | 1011 |
| bad or expired token | 4401 (no `ended` message) |
| session ended or already connected | 4409 (no `ended` message) |

A session opened but never connected ends after 30 s (`no_connection`). `used_seconds` counts whole
seconds from the first returned frame, at most `max_seconds`: the figure ai-service charges.

## Settings (`TRYON_GPU_*`)

`SERVICE_KEY` (required; the service refuses to start without it), `BACKEND` (`fake` or `wearact`),
`MAX_SECONDS_LIMIT`, `CONNECT_TIMEOUT_SECONDS`, `IDLE_SECONDS`, `TOKEN_GRACE_SECONDS`,
`MAX_GARMENT_BYTES`, `MAX_FRAME_BYTES`, and for `wearact`: `WEARACT_ROOT`, `WEIGHTS_DIR`, `LATENT_HW`,
`OUTPUT_QUALITY`.

## Run

```sh
uv sync
uv run pytest -q
uv run ruff check
TRYON_GPU_SERVICE_KEY=dev uv run uvicorn tryon_gpu.main:app --port 8010   # fake backend
```

The `wearact` backend needs a GPU that holds the bf16 model (H100 or L40S), the WearAct repository at
`WEARACT_ROOT` with its requirements, and the weights at `WEIGHTS_DIR` (`Wan2.2-TI2V-5B/`,
`WearAct-480p/model.safetensors`); on Modal they live in the volume `wearact-data`.

## Modal

```sh
modal secret create mirra-wearact TRYON_GPU_SERVICE_KEY=<key>   # once; = ai-service SELFHOST_TRYON_KEY
modal run tryon_gpu/modal_app.py::cache_prompts                 # once, and after prompts.py changes
modal deploy tryon_gpu/modal_app.py                              # app mirra-wearact-live, H100, 0..1
python scripts/tryon_live_client.py stream --url https://<workspace>--mirra-wearact-live-wearactlive-serve.modal.run \
    --video clip.mp4 --garment garment.png --seconds 15 --fps 30 --out out/live
```

Frame rate depends on the decoder (`TRYON_GPU_DECODER`, read at `modal deploy`):

- `tae` (default): TAEHV's tiny decoder replaces Wan's on the loaded VAE (`backends/tae.py`); one H100
  keeps up with 30 fps, 0.62 s median latency (`docs/evidence/webcam-modal-tae.md`).
- `wan`: WearAct's own decoder, slightly sharper; one H100 keeps up with 20 fps, not 24
  (`docs/evidence/webcam-modal-phase2.md`).

ai-service's `SELFHOST_TRYON_FPS` must match (30 or 20). `cache_prompts` keeps the T5 embeddings of
the prompts in the volume (`/data/cache/prompt-embeds.pt`), so a cold start does not build the 11 GB
text encoder; without that file, or after a prompt changed, it does, and the log says so.

`python scripts/webcam_gpu.py on --minutes 10` starts the GPU beforehand, says when it is ready and
stops it when the time is over; `off` stops it now and `status` says whether the app is deployed.
Both stop the containers and keep the app deployed. `modal app stop mirra-wearact-live` undeploys
it: the shop's webcam then fails until the next deploy, so keep that for an emergency.

Modal may stop the container that opened a session and send the browser's WebSocket to a new one.
So `POST /v1/sessions` also saves the session in the Modal Dict `mirra-wearact-sessions` (created on
first use), and a container that gets a WebSocket for a session it does not know takes it from
there (`src/tryon_gpu/handover.py`); at most one container does. Without the Dict, the session is
served only by the container that opened it.

## Licence

WearAct-480p's weights are CC BY-NC-ND 4.0: non-commercial use only. The WearAct code is used unmodified.
