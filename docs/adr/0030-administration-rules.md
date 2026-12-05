# ADR 0030: administration: customers, staff invitations, settings editor, reports and reviews (C9)

- Status: accepted by default (owner asked to continue on 2026-12-05; open to veto). Plan
  `docs/plans/c9-administration.md` rev 1.
- Context: B1 `UC11`, `UC24`–`UC27`; B2 the same; B4 `users`, `auth-tokens`, `reviews`, `settings-setting-history`; B5 `2-5`,
  `3-1`–`3-4`, `4-3`, `6-2`, `7-1`, `7-2`; B6 `3-1`, `3-2`, `3-4`, `4-5`; B7 `4-4`; B8 A08–A11, S19; ADRs 0027–0029.

## Decisions

D1–D25 of the plan's section 9 are adopted. Those that depart from or add to the design:

- **Who**: Staff read customers, Admin locks them (B5 3-4 said Admin only); invitations as STAFF or ADMIN (B2 said
  STAFF); refusals of self-lock and of removing the last active Admin are `VALIDATION_ERROR` with `extensions.reason`; the
  B5 7-1 codes are used instead of B2's (D1–D4).
- **Invitations**: a resend route `POST /admin/staff/{id}/invitation`; revoking is locking; unlocking a never-activated
  account sends a new link; a used e-mail (customer or staff) is `EMAIL_TAKEN`; e-mails are never freed (D5–D7, D10).
- **Sessions**: locking or changing a role revokes refresh tokens; access tokens expire within 15 minutes; no mail on
  lock or unlock (D8, D9).
- **Reviews**: one per order line (B4's key), by the signed-in owner of a delivered order, never edited; ratings
  computed live and shown with one decimal; authors shown as "Anh N."; a moderation list `GET /admin/reviews` (D11–D15).
- **Reports**: by order creation day in Vietnam time; revenue counts delivered orders with shipping; ten top products
  (the AI tool keeps five); a try-on → purchase rate from ai_service's tried pairs; CSV with BOM and formula escaping
  (D16–D18).
- **Service keys**: core calls ai_service with its own key (`AI_SERVICE_KEY` ↔ ai `INTERNAL_SERVICE_KEY`), separate
  from the key ai_service uses towards core (B5 2-5) (D19).
- **Retention and terms** (ADR 0029): raising `photo.retention_days` requires a newer `terms_version` in the same request;
  lowering it does not (D20).
- **Settings in ai_service**: the cache lives 60 s and is dropped on `settings.updated` (D22).
- **Size charts** are edited by Admin in the settings screen, without history (D23); charts are drawn without a library
  (D24).

## Consequences

- Migration 0009 adds `reviews` and the `auth_tokens (user_id, kind)` index.
- After C9 the owner can create Staff accounts from A09 with their own Admin login; the assistant still creates none.
