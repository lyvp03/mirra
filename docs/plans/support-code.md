# Plan: support code, handing a conversation to Staff (ADR 0046; rev 2, 2026-12-24, accepted)

Design: B1 `UC15`, `UC27`, `UC28`; B4 5-6, 5-7, 5-8; B5 1-4, 4-1, 7-2; B7 4-3 (cards), 5-4, 6-2; B8 `screen-list`.
ADRs 0042, 0043, 0046. Plans `assistant`, `c9-administration`, `c10-ai-screens`.

## 1. What exists

- ai_service: `api/chat.py` (prefix `/chat`) with the owner check on `/conversations/{id}/...` for accounts and
  guest sessions; `api/admin.py` and `services/trace.py` (UC28, Admin only, messages + actions + costs + traces).
- `ChatMessage.cards` holds `products`, `outfit`, `orders`, `stock` cards (`domain/cards.py`); `PendingAction`
  holds `tool_name`, `args`, `status`. Migrations stop at `0008`.
- core: `GET /settings/public`, a settings registry that marks keys public (`domain/settings.py`).
- web: `ChatPanel` header (new conversation, close; `embedded` for the back office); `admin-frame.tsx` sidebar;
  A01 searches orders with `?q=`; A08 shows a customer to Staff.

## 2. Files

| Service | Files |
| --- | --- |
| core_api | `domain/settings.py` (four `support.*` keys, public, empty default), seed, tests |
| ai_service | migration `0009_add_conversation_support_code.py`; `models/conversation.py`; `domain/support.py` (`SupportCode`: make, normalise, format; `SupportFacts.from_records`); `repositories/conversation.py` (`find_by_support_code`, `set_support_code`); `services/support.py` (`SupportService.issue_code`, `lookup`); `schemas/support.py`; `api/support.py`; one route in `api/chat.py`; `agent/prompts/role_customer.md`, `role_guest.md`; `docs/api/ai-service.openapi.json` regenerated |
| web | `components/chat/support-panel.tsx` + a header button in `chat-panel.tsx`; `lib/api` calls and zod schemas; `app/(admin)/admin/support/page.tsx`, `components/admin/support.tsx`; sidebar link; `messages/vi.json`, `messages/en.json` |

## 3. Flow

1. Customer or guest opens "Liên hệ nhân viên" (only after the first message, never in `embedded` mode). The panel
   reads `support.*` from `/settings/public`; an empty key is left out; all empty → the panel says the shop has no
   channel set and still offers the code.
2. "Lấy mã hỗ trợ" → `POST /ai/v1/chat/conversations/{id}/support-code` → `{code}`. The service returns the stored
   code or makes one; on a unique violation it tries again (at most 3 times, then `INTERNAL_ERROR`).
3. The panel shows `XXXX-XXXX`, a copy button and `mailto:{support.email}?subject=Mirra – mã hỗ trợ XXXX-XXXX`.
4. Staff open `/admin/support`, type the code (`?code=` in the address so a reload keeps it) →
   `GET /ai/v1/support/conversations/{code}`:
   `{conversation: {actor_role, user_id|null, created_at, last_message_at, message_count},
     facts: {products: [{slug, name, color}], outfits: [{items: [{slug, name, color}]}],
             cart_actions: [{slug, name, color, size, quantity, status}], order_codes: [str]},
     messages: [{role, content, cards, created_at}]}`.
5. The screen shows the facts first (order codes → `/admin/orders?q=`, customer → `/admin/customers/{id}`), then
   the conversation read only, cards drawn by the components the chat already has.

## 4. Points the ADR leaves open, decided here

1. **Owner check** reuses the chat routes' check; another person's conversation answers `NOT_FOUND`, as they do.
2. **Facts are built in `domain`** from records passed in (pure, unit tested); the service only loads them.
3. **Order codes**: core's codes are YYMMDD + 4 digits, so
   `(?<!\d)[1-9]\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{4}(?!\d)` over USER and ASSISTANT text, unique, in
   order of appearance, at most 10. A bare `\d{10}` would list phone numbers (10 digits, starting with 0) as orders.
4. **Products** are unique by slug and colour, at most 20, newest last; `orders` and `stock` cards are ignored
   (they belong to Staff conversations, which never get a code).
5. **Staff conversations**: `issue_code` refuses a conversation whose `actor_role` is STAFF or ADMIN
   (`FORBIDDEN`), so the back office's own chats never reach the lookup.
6. **Error codes** are existing ones only (B5 7-1): `NOT_FOUND`, `FORBIDDEN`, `VALIDATION_ERROR` for a code that
   is not 8 base32 characters after normalising.

## 5. Tests

| Id | Level | What |
| --- | --- | --- |
| SC-01 | unit | `SupportCode`: alphabet, length, `xxxx-xxxx` and lower case normalise, I/L/O/U refused |
| SC-02 | unit | `SupportFacts`: products and sets from cards, cart actions with status, order codes (10 digits only, no 11-digit part, unique, capped), guest has no `user_id` |
| SC-03 | integration | `issue_code`: owner gets a code, same code twice, other account and other guest session `NOT_FOUND`, Staff conversation `FORBIDDEN`, retry on collision |
| SC-04 | integration | lookup: Staff and Admin 200, Customer and Guest `FORBIDDEN`, unknown `NOT_FOUND`, malformed `VALIDATION_ERROR`, body has no traces, costs or flags |
| SC-05 | core | four keys public with empty default, listed by `/settings/public`, editable by the Admin |
| SC-06 | web | chat control hidden before the first message and in `embedded` mode; panel shows only set channels; code fetched, copied, mailto subject |
| SC-07 | web | sidebar link for Staff and Admin; `?code=` loads facts and messages; links to A01 and A08; `NOT_FOUND` message |
| SC-09 | unit | the migration's copy of the code pattern equals the domain's; the database CHECK accepts exactly the alphabet |
| SC-10 | unit | `docs/api/*.openapi.json` equal the documents the apps generate (both services): a route change without an export fails the unit run |
| SC-08 | eval | 4 cases (complaint, refund dispute, "cho gặp nhân viên", English) expect the pointer to the control and no phone number or e-mail. Uses the real model: the owner decides when to run it |

## 6. Commits

1. `feat(core): support contact settings`
2. `feat(ai): conversations get a support code` (migration, model, repository)
3. `feat(ai): support code and Staff lookup routes` (domain, service, schemas, routes, openapi)
4. `feat(ai): role prompts point to the shop's staff`
5. `feat(web): contact panel in the shop chat`
6. `feat(web): support lookup screen for Staff`
