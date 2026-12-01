# Plan: identity (roadmap C1, UC01–UC03, rev 1, 2026-12-01)

Design: B1 `UC01`–`UC03`, `6-2`; B2 `UC01`–`UC03`; B4 `users`, `auth-tokens`; B5 `2-1`, `2-2`, `3-1`, `6-2`,
`1-5`; B6 `3-1`, `3-5`; mockups S11–S14. Class and method names follow B6.

## 1. core_api

| Layer | Content |
| --- | --- |
| Database | migration 0002: `users`, `auth_tokens` (B4), index on `auth_tokens.user_id` |
| domain | `UserStatus`, `TokenKind` and lifetimes, `PasswordPolicy`, `OneTimeTokenService` (over a token store protocol, so the domain stays pure) |
| core | `TokenSigner` / `Rs256Signer` with JWKS: current key plus previous public keys; `kid` is the key's RFC 7638 thumbprint |
| adapters | `PasswordHasher` / `Argon2Hasher`, `LoginThrottle` / `RedisLoginThrottle`, `EmailQueue` / `RedisEmailQueue`, `EmailSender` / `SmtpEmailSender`, a dev sender writing to a folder, `TemplateRenderer` |
| services | `AuthService` (all of B6), `ProfileService.get_me` |
| api | `/auth/*` (B5 `3-1`), `/.well-known/jwks.json`, `GET /me`, a stricter per-IP limit on login, register, forgot and resend |
| workers | `EmailConsumer` (stream `mirra:jobs:email`, group `core-worker`); commands `run` and `create-admin` |

## 2. Behaviour the design leaves open

1. Failed sign-ins are counted per e-mail, whether or not the account exists, so answers do not reveal accounts.
   The 6th attempt within 15 minutes is refused with `locked_until`; wrong passwords report
   `attempts_remaining` (mockup S11). A password reset clears the count.
2. An unknown e-mail costs the same hashing time as a wrong password.
3. Revoking a refresh token (logout, reset, reuse) sets `used_at` **and** expires it. So only a token that was
   rotated, and has not expired, counts as reuse; replaying a revoked one cannot end newer sessions.
4. Reuse of a rotated token revokes every refresh token of the user (B5 `2-1`). The web therefore refreshes
   from one place only, also across tabs.
5. Password length 8–128 (8 from B1; the upper bound keeps hashing cheap). Phone is optional (mockup S12,
   column of B4). Terms must be accepted.
6. The e-mail consumer deletes each handled message and leaves `params` out of dead letters: both hold one-time
   tokens, and Redis is shared with the AI service.
7. UC01 step 4 ("opens the link and is signed in"): `verify_email` returns nothing (B6). The web signs the new
   user in right after registration, so the link opened in the same browser lands signed in; in another browser
   the screen offers to sign in.
8. No SMTP configured: in dev the mails are written to `core_api/.outbox/`; elsewhere the worker refuses to start.

Added after the security review of the first implementation:

9. Whatever issues or ends sessions or links locks the account row first, then token rows. So ending all sessions
   (reuse, reset) cannot miss one being opened, and a sign-in checked against a password that has since changed is
   refused. No database connection is held while hashing; hashing runs on four threads of its own.
10. Signing out with a rotated, unexpired refresh token is reuse too: someone else holds its successor.
11. Choosing a password ends every other reset and set-password link of the account.
12. A mail or event that cannot be queued after the commit does not fail the request (B5 `6-2`); the user asks for
    the mail again. `/password/forgot` therefore stays 202.
13. An address must be one plain address (no lists, display names or control characters). SMTP checks the server
    certificate. Production refuses to start without `PUBLIC_WEB_URL`.

Known and accepted for now: asking for a mail is limited per IP only; `/password/forgot` takes a little longer for
an existing address; requests have no body size limit (to set at the proxy before deployment).

## 3. web

`(auth)/login`, `register`, `verify-email`, `reset-password` (S11–S14); session kept in memory and restored by
one shared refresh call (Web Locks across tabs); calls attach the token and retry once after refreshing; account
menu with sign out, and the "verify your e-mail" banner (UC01). Header, promo bar and footer move closer to the
mockups; the language switch sits in the footer.

Mockup elements with no API behind them are left out: newsletter box (owner, 2026-12-01), "change registration
e-mail" (S13), guest order lookup (S11, arrives in C5). The promo bar says 7 days for returns (owner,
2026-12-01; the seed FAQ), not 14.

## 4. ai_service

`JWKS_URL` points at core (`.env.example`, compose). No code change expected.

## 5. Tests

| ID | Checks (B9 A1, A2, B1–B3 included) |
| --- | --- |
| ID-01 | domain: password policy, one-time tokens (kind, expiry, reuse), key thumbprint |
| ID-02 | register: unverified account, e-mail queued, duplicate, weak password, terms |
| ID-03 | verify e-mail, resend, expired and used links |
| ID-04 | login: cookie flags, claims, 5 failures lock, locked account, unknown e-mail |
| ID-05 | refresh rotation, reuse ends every session, concurrent refresh, logout |
| ID-06 | forgot and reset: always 202, single use, sessions revoked |
| ID-07 | staff sets a password from an invitation token |
| ID-08 | JWKS, previous key still accepted, `/me` |
| ID-09 | e-mail consumer, templates, dev outbox, admin command |
| WID-01..04 | web: session and refresh, forms and errors, screens in the browser (API mocked) |
| E2E | real services on one machine: register, open the mailed link, sign in; `ai_service` accepts the token (consent, quota) |

## 6. Progress

2026-12-01: done and committed on the owner's machine (not pushed, so CI has not run).

- core_api: 136 tests (unit and integration), including the behaviour of section 2, items 9–13.
- web: S11–S14, session in memory with one refresh across tabs; 124 unit and 36 browser tests (API mocked).
- E2E: `scripts/e2e_identity.py` passes 58 of 58 checks (core API, core worker, AI service). A one-off run in a
  real browser against the real core API also passed: register, mailed link, reload in two tabs, sign out,
  password reset.
- Not checked: the compose services of core and web (images are not built yet, plan C0).

