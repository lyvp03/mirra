# ADR 0011: the sensitive-photo check of UC12.2 waits for the provider choice

- Status: replaced by ADR 0014 (2026-11-29)
- Context: roadmap decision D3; B1 `UC12` (UC12.2: "not a sensitive photo"); B6 `4-2`

## Context

UC12.2 rejects sensitive photos. B6 designs `ImageValidator` with a `PersonDetector` only, which finds people
and body landmarks and cannot judge content. The try-on provider is not chosen yet; several providers moderate
uploads themselves.

## Decision

Do not add a content classifier now. When the provider is chosen (roadmap track P):

- if it rejects sensitive images, map that rejection to `INVALID_PERSON_PHOTO`;
- if it does not, add a classifier adapter behind `ImageValidator` before real users upload photos.

## Consequences

Until then UC12.2 is only partly implemented: format, size, one person and full body are checked, sensitive
content is not. This must be closed before any release with real users.
