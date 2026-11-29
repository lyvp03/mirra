# ADR 0014: sensitive photos are checked with OpenAI moderation

- Status: accepted (owner, 2026-11-29). Replaces ADR 0011.
- Context: B1 `UC12.2` ("not a sensitive photo"); B6 `4-2` designs no class for it.

## Decision

- New adapter `ImageModerator`; `OpenAIImageModerator` calls `POST /v1/moderations`
  (`omni-moderation-latest`, free). `TryOnService.upload_photo` asks it after the local checks (type, size, one
  full-body person), with a copy of at most 1536 px and without metadata.
- A photo flagged `sexual`, `violence/graphic` or `self-harm*` is refused with `INVALID_PERSON_PHOTO` and a
  Vietnamese reason, and is not stored. Plain `violence` does not refuse a photo.
- Fail closed: when the photo cannot be judged (no key, error, unexpected answer; one retry), the upload is
  refused with 503 `FEATURE_DISABLED`. This differs from the chat guardrail, which lets a message pass.
- `PHOTO_MODERATION=off` turns the check off, for local development.

## Consequences

- Customers' photos are sent to OpenAI. The photo terms (`tryon.terms_version`) must say so before release, and
  the version must change when they do.
- The endpoint judges images for sexual content, graphic violence and self-harm only; its `sexual/minors`
  category covers text. It is not a check for photos of children.
- Webcam snapshots are not checked: they come from a session of a consenting customer and are only stored.
- If the try-on provider moderates uploads too, both checks stay.
