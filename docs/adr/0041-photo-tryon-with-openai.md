# ADR 0041: photo try-on with OpenAI's image edit API

- Status: **accepted** (owner, 2026-12-22: chose OpenAI after the trial below, at medium quality).
- Context: B1 `UC12`, `UC13`, `UC32`; B5 `1-3` (quota answer), `7-2`; B6 `4-2`; ADR 0003 (garment-only
  pictures), 0014 (consent names every processor), 0023 (FASHN), 0029 (versioned terms).

## Context

ADR 0023 chose FASHN for photo and video try-on. It has never run for real: it needs a paid top-up
(7.50 USD at least) and a public webhook address, which a laptop running the shop does not have. The
owner asked whether OpenAI, already paid for chat and moderation, could do the photo try-on. The
garment-only pictures of ADR 0003 were made with the same model (`gpt-image-2.5-sunburst`).

Trial on 2026-12-22 (pictures and comparison sheets in the owner's `mirra-export/evidence/
thu-do-gpt-2026-12-22`, outside the repo): 2 webcam frames of the owner in a loose hoodie, 3 tops
(a sheer lace blouse, a cable-knit cardigan with an embroidered monogram, a floral strappy top), low and
medium quality. 11 of 12 pictures came back in 11-16 s, at 0.023 USD (low) and 0.025-0.029 USD (medium)
each, 0.276 USD in all. Face, glasses, hair in front of the clothes, room and light were kept; the hoodie
was removed completely; lace, knit, buttons, monogram, straps and print matched the product picture.
One picture (the lace blouse, low quality) was refused by OpenAI's output check as `sexual`, a false
positive on sheer lace; the same blouse came back normally in the three other runs.

## Decision

1. **A second photo provider, `openai`**: `OpenAITryOnProvider` (`adapters/openai_tryon.py`) behind
   `TryOnProvider`, chosen by `TRYON_PROVIDER=openai` with the existing `OPENAI_API_KEY`;
   `OPENAI_TRYON_MODEL` (default `gpt-image-2.5-sunburst`) and `OPENAI_TRYON_QUALITY` (default `medium`,
   the owner's choice: medium costs about 0.006 USD more than low and is sharper). `model_id =
   "openai:<model>"`, priced at 0.03 USD a picture. FASHN stays and is switched back by configuration.
2. **Synchronous provider**: one `POST /v1/images/edits` with the customer's photo and the garment picture
   returns the picture. Two additions to B6 `TryOnProvider`: `synchronous` (the runner reads the result
   right after `submit_image` and applies it in the same run) and `supports_video`. The picture is kept
   in the worker's memory for 30 minutes; after a restart `fetch_result` answers FAILED, so the job fails
   (the customer keeps the use) instead of waiting 10 minutes for the timeout.
3. **Input**: the photo is turned upright (EXIF) and the output size follows its aspect ratio (long edge
   1536, both edges multiples of 16, at most 3:1), so the model never reframes the customer. The prompt
   (`agent/prompts/tryon_openai.md`) says what to keep (face, hair, pose, body, background, light), what
   to replace (only the clothes the garment covers) and to take nothing but the clothes from the product
   picture, which may be a garment alone, a composed set or, without a FLAT_LAY, a model photo.
4. **A blocked picture** (`moderation_blocked`) is asked for once more; blocked twice, the job fails with
   `PROVIDER_ERROR` and the use is given back. Other errors are not retried.
5. **No video**: `submit_video` and `POST /tryon/jobs/{id}/video` answer `FEATURE_DISABLED`. B5 1-3 `GET
   /tryon/quota` gets `video_available` (default true); the web hides the video part and the video count.
6. **Consent**: a new terms version `2026-12-openai` (the photo point names OpenAI and its API data
   policy, no videos in the limits); the owner moves `tryon.terms_version` to it when switching.

## Consequences

- Photo try-on works on the owner's laptop with no new account, top-up or public address.
- About 0.03 USD a picture instead of FASHN's 0.075; one picture takes 10-60 s, during which the job
  stays PENDING and one worker message is busy (the stream reclaims after 300 s; two attempts at most
  120 s each stay under it).
- No video try-on (UC13) while `openai` is on. A general image model may redraw small parts of the face;
  the trial showed none, the B9 grading should check it on more people.
- Model names change often (OpenAI retired `gpt-image-1` and others in 2026): the model is a setting.
