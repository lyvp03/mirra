# ADR 0015: `/admin` is guarded in the browser, not in the Next middleware

- Status: accepted (owner, 2026-12-01)
- Affects: B3 `2-4` (`middleware: session check, role guard for /admin`)

## Context

B5 `2-1` keeps the access token in the browser's memory only, and sends the refresh cookie
(`mirra_refresh`) only to `/api/v1/auth`. A request for a page under `/admin` therefore carries neither, and the
Next middleware (`proxy.ts` since Next 16) cannot know who is asking.

## Decision

The admin layout checks the role in the browser, after the session has been restored, and sends anyone else to
the sign-in screen. No data depends on this check: every admin endpoint verifies the token and the role itself
(B5 `2-6`), so a changed client sees an empty frame at most.

## Alternatives rejected

- Widening the cookie path so page requests carry the refresh token: departs from B5 `2-1`, exposes the
  long-lived token to every page request, and the middleware would have to spend or inspect it.
- A second, readable "role" cookie: a hint the client can forge, with its own lifetime to keep in step.

## Consequences

Admin pages are not rendered with private data on the server (B5 `2-1` point 5 already says private pages load
their data in the browser).
