# Plan: self-hosted try-on and scaling the webcam (UC33) — proposal, rev 1, 2026-12-14

Status: **proposal**. Nothing here is decided. A choice of direction is recorded in a new ADR (it changes the
providers of ADR 0023 and ADR 0033) before any code is written.

Design: B6 `4-3` (`RealtimeTryOnProvider`), `4-2` (`TryOnProvider`); B5 `5-4`; B1 `UC33`, `6-1`; ADR 0033.

## 1. Open-weight models (searched 2026-12-10)

| Model | Kind | Weights | Licence | Fit for Mirra |
| --- | --- | --- | --- | --- |
| WearAct (arXiv 2612.13700) | live streaming video try-on, Wan2.2-5B, 2-step causal | the paper says released (WearAct-480p on HF and ModelScope); **no link found yet** | not stated | the only open candidate for a live webcam; 22 fps, 537 ms end-to-end per frame; GPU not stated |
| MagicTryOn 14B / 1.3B / Turbo | offline video try-on, Wan2.1 | `LuckyLiGY/MagicTryOn*` | CC BY-NC-SA 4.0 | offline clips only; needs mask, agnostic and DensePose preprocessing |
| FASHN VTON v1.5 | photo try-on, maskless, pixel-space MMDiT | `fashn-ai/fashn-vton-1.5`, about 2 GB | Apache-2.0 | photo try-on (UC12) on one small GPU |
| Leffa | photo try-on | yes | MIT (check the base checkpoints) | photo try-on |
| CatVTON, IDM-VTON, FitDiT | photo try-on | yes | CC BY-NC-SA 4.0 | academic use only |

Quantisation: weight-only (GGUF, INT4) saves memory but rarely speeds diffusion up, which is compute-bound;
FP8 W8A8 on Ada or Hopper GPUs does. A 2-step distilled model loses garment detail first. Measure BF16 before
quantising.

## 2. Proposed direction (hybrid)

1. The live webcam stays on iKawn for the defence demo.
2. FASHN VTON v1.5 is self-hosted as a second photo `TryOnProvider`, next to the FASHN API.
3. The thesis compares self-hosted and API: latency, cost per try-on, image quality, on the same interface.
4. Optional, last: a `selfhost` realtime adapter for WearAct, once its weights and licence are confirmed and
   BF16 frame rate has been measured on a rented GPU (hourly, not monthly).

## 3. Scaling the live webcam

Constraint: one GPU streams one session at a time, so concurrent webcam customers = GPUs.

1. **More GPUs.** A pool of GPU workers; a scheduler in Redis keeps which worker is free. Autoscaling (RunPod
   Serverless or Kubernetes GPU nodes) with one or two warm workers, since loading the model takes tens of
   seconds.
2. **More sessions per GPU** (a constant factor): 480p instead of 720p, about 15 fps, FP8 or TensorRT, a small
   VAE decoder (TAEHV), a larger GPU.
3. **Overflow and fallback.** `RoutingRealtimeProvider` implements `RealtimeTryOnProvider`, tries the
   self-hosted pool first and iKawn when the pool refuses. When both refuse, `REALTIME_PROVIDER_ERROR` as today
   (`WebcamService.open` already returns the reservation), and the page offers photo try-on (UC12).
4. **On-device AR** (pose tracking plus a 2D or 3D garment) scales without servers but looks far less real.
   Out of scope.

Existing limits that already bound the cost per customer: 20 s per session, the daily session limit, the
sweeper (ADR 0033 item 4).

## 4. Gaps in the code for a routing provider

`RealtimeTryOnProvider` carries `model_id` and `startup_seconds` per provider, not per session:

1. **Cost records** use `self._deps.provider.model_id` (`services/webcam.py`, `_close`): a routed session must
   be charged at the unit price of the provider that served it. Proposal: `ProviderSession` gains `model_id`,
   stored on the webcam session.
2. **`stop_session(ref)` and `used_seconds(ref)`** get only the ref: the router must know which provider owns
   it. Proposal: the router prefixes the ref (`ikawn:<id>`, `selfhost:<id>`); `provider_session_ref` is
   `String(100)`, enough for a prefix.
3. **Availability** returns one `provider` name (`services/webcam.py`, `availability`), and the sweeper adds one
   `startup_seconds`: the router answers the name of its first choice and the largest `startup_seconds` of its
   providers. The browser connects with the client of `provider_session.provider`, per session already
   (`web/src/lib/tryon/realtime.ts`), but `webcam-view.tsx` also preloads the SDK and shows the slow-start
   screen from `availability.provider`: after an overflow it may have preloaded the wrong SDK (slower start,
   not a failure) and must take the slow-start choice from the session's provider instead.

## 5. Tests (if built)

Router: first provider serves; first refuses and second serves; both refuse gives `REALTIME_PROVIDER_ERROR`
and the reservation returns; stop and usage reach the owner of a prefixed ref; the cost record carries the
serving provider's `model_id`. Self-hosted photo provider: same contract tests as the FASHN adapter, with a fake
HTTP server.
