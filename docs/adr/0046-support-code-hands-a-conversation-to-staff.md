# ADR 0046: a support code hands a conversation to Staff

- Status: **accepted** (owner, 2026-12-24: the shop's own contact channels rather than a ticket system, "nhưng có
  cách nào để staff nắm dc context k", and a summary built from stored data rather than by a model; then "ok duyệt,
  làm luôn đi").
- Context: B1 `UC15`, `UC28`; B4 5-6 `conversations`, 5-7 `chat_messages`, 5-8 `pending_actions`; B5 4-1, 7-2;
  B7 5-4 (role prompts), 6-2; B8 `screen-list`; ADR 0042; plan `docs/plans/support-code.md`.

## Context

The assistant cannot pass a case to a person. `scope_classifier.md` keeps complaints in scope, but nothing
follows: the assistant can only quote a policy. Three ways were weighed:

1. Contact channels only. Cheap, but Staff answer the phone with no idea what was said in the chat.
2. A ticket system in core (table, states, Staff screen, e-mails both ways). Complete, but a milestone of its own
   and more than the thesis needs.
3. Contact channels plus a code that lets Staff open that one conversation.

What exists does not cover option 3: `GET /ai/v1/admin/conversations/{id}` (UC28) is Admin only and also returns
spans, costs and guardrail flags; the customer page links to it for the Admin only (plan C10 rule 19); and a
guest's conversation has no account to find it by.

`chat_messages` keeps the text and the cards, `pending_actions` the write actions with their arguments. The
arguments of read tools (an order code given to `get_my_orders`) are only in the checkpoint and in Langfuse.

## Decision

Option 3.

1. **Contact channels** are four public settings in core (UC27): `support.phone`, `support.zalo`,
   `support.email`, `support.hours`, strings, empty by default; an empty one is not shown.
2. **Support code.** `ai.conversations` gets `support_code varchar(8) NULL UNIQUE`. A code exists only when the
   conversation's owner asks for one: `POST /ai/v1/chat/conversations/{id}/support-code` (the signed-in owner or
   the guest session that owns it, the same check as the other chat routes; idempotent, the same code each time).
   Eight characters of Crockford base32 (no I, L, O, U), shown as `XXXX-XXXX`. Handing the code over is the
   customer's consent: Staff cannot list or browse conversations.
3. **Lookup for Staff.** `GET /ai/v1/support/conversations/{code}`, Staff and Admin, read only. Case and the dash
   are ignored. It returns the conversation (role, `user_id` for a Customer, times, message count), the facts of
   point 4 and the messages (USER and ASSISTANT text with their cards). No spans, prompts, costs or guardrail
   flags: those stay with UC28. An unknown code answers `NOT_FOUND`.
4. **Facts without a model**, from stored data only:
   - products and outfit sets shown, from `chat_messages.cards`;
   - `add_to_cart` actions with colour, size, quantity and their status, from `pending_actions`;
   - order codes mentioned: numbers in the messages that read as core's codes (YYMMDD and four digits, first digit
     not 0, so Vietnamese phone numbers are left out), in order of appearance, each linked to the order search of
     A01. They are text, not proof: Staff check each one in core, which checks the role again;
   - for a Customer, a link to the customer page A08.
5. **Web.** The shop's chat header gets "Liên hệ nhân viên" once the conversation has a message. It opens a
   panel with the channels that are set, a button that fetches the code, a copy button and an e-mail link whose
   subject carries the code. The back office gets a screen `/admin/support` ("Hỗ trợ khách", Staff and Admin):
   a code field, the facts, then the conversation.
6. **Prompts.** `role_customer.md` and `role_guest.md` gain one rule: on a complaint, a refund or return dispute,
   a request for a person, or a problem the tools cannot solve, say in one sentence that the customer can tap
   "Liên hệ nhân viên" in the chat header. Never write a phone number, an e-mail address or a code.
7. **No summary by a model for now.** If one is added later: only when Staff ask for it, labelled as written by
   AI next to the messages, no amounts, every order code checked against the facts, cost recorded under its own
   feature.

## Consequences

- Departs from B4 5-6 (one column), B5 4-1 (two routes), B5 7-2 (four keys), B7 5-4 (one rule in two role
  prompts) and B8 (one screen, one chat control). UC28 and its Admin-only data are unchanged.
- The shop learns of a case only when the customer gets in touch, and nothing records whether it was answered.
  That is the accepted limit of option 3; a ticket system can come later and reuse the code.
- A code stays valid as long as the conversation is kept (retention unchanged) and cannot be revoked. The panel
  says that whoever has the code can read the conversation.
- The back office's embedded chat (ADR 0042) gets no such control: Staff and Admin are the people it would reach.
- Guessing a code is not practical: 32⁸ ≈ 10¹² values, and the lookup needs a Staff or Admin token.
