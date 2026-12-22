# ADR 0042: an assistant screen for Staff and Admin

- Status: **accepted** (owner, 2026-12-22: "làm chat cho nhân viên và admin", then "màn hình chat của
  staff và admin phải lớn hơn và theo dõi được các thông tin").
- Context: B1 `UC15`, `UC16` (actors Guest, Customer, Staff, Admin); B7 4-2 (tools by role), 4-6;
  ADR 0021 item 4; plan C7 decision D10 ("no chat launcher in the admin shell").

## Context

Since C7 ai_service gives Staff and Admin their tools (`list_orders`, `update_order_status` with a
confirmation, `low_stock`, and `sales_report` for the Admin), and they run on the real core with the
caller's own token. But nobody in the back office could reach them: the web made a chat for guests and
Customers only, C7 D10 left the chat button out of the admin shell, and `CHAT_STAFF_ENABLED` was false
by default, so ai_service answered Staff and Admin with FORBIDDEN. B8 has no screen for it.

The owner wants the back office's chat larger than the shop's 440 px dialog, and able to keep an eye on
the shop's state while talking.

## Decision

1. **A screen `/admin/assistant`** ("Trợ lý AI", second in the sidebar, Staff and Admin): the chat fills
   the page's main column (the shop's `ChatPanel` in an `embedded` mode: a page heading, no close
   button), and a 20 rem **watch column** sits beside it: orders awaiting confirmation, failed
   deliveries, variants running low (the first five, the totals and a link to A01/A05), and for the
   Admin the revenue of the last 7 days (A10's summary). The column refreshes every 30 seconds and at
   once when the chat confirms `update_order_status` (the confirmation invalidates `ADMIN_KEY`, the
   prefix of every back-office query).
2. **The chat of a signed-in account** is made for every role. The shop's floating button stays for
   guests and Customers; Staff and Admin chat on their screen only. The panel greets them and offers
   questions of their own (Admin: also the sales).
3. **`CHAT_STAFF_ENABLED` defaults to true**; false still closes the back office's chat. Production and
   the templates already set true (plan C11).
4. Tool step labels for `list_orders`, `update_order_status`, `low_stock` and `sales_report`.

## Consequences

- C7 D10 is replaced: the admin shell has an assistant, though on its own page instead of a launcher.
- No new endpoint: the watch column reads core's existing Staff and Admin routes, and the browser is
  not trusted for any of it (core checks every request, ai_service checks the role and the tools).
- The chat of a Staff or Admin account is kept in the browser under that account's keys, like a
  Customer's.
