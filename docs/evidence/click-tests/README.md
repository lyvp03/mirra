# Click-test evidence (C1–C9), 2026-12-02 → 2026-12-05

Browser click tests run by agents against the real local services (core_api, ai_service, web on
`localhost`), on the fake payment gateway and fake try-on providers. Each folder is one run: a scenario
(`scenario.md`, Vietnamese, steps with the expected result and the design source), the raw results
(`*.json`, `*.txt`) and screenshots in `shots/`.

- Screenshots are **not** in git (see `.gitignore`); they stay in the owner's working copy. Paths inside the
  JSON files still point at the agent's former scratch folder; the file names are the same under `shots/`.
- Accounts are throw-away `uitest*@example.com` customers. Passwords, tokens and links with tokens are
  replaced by `<redacted>`; bearer tokens were already truncated when logged.
- A FAIL here is a finding of that day. Each was fixed and covered by a unit or Playwright test; the fixes are
  recorded in the plan named in the last column.

| Run | Scope | Result (raw) | Plan |
| --- | --- | --- | --- |
| `agent-uitest2` | C1–C3 on desktop + mobile: catalog and search (UC05), accounts (UC01–UC03), FAQ (UC21), chat, language switch | 99 PASS, 8 FAIL | `c2-*`, `c3-*` |
| `agent-uitest3` | Retest of catalog and chat after the C3 fixes, desktop (d1–d4) and mobile (m1–m4) | 53 PASS, 6 FAIL (mobile chat layout) | C3 |
| `agent-uitest4` | C4: guest cart, cart merge on sign-up, customer cart, profile S15 (UC04, UC06) | screenshots only | C4 |
| `agent-uitest5` | C4: profile S15 and address book S16, `?next=` after sign-in (UC04) | 36 ĐẠT, 1 LỖI | C4 |
| `agent-uitest6` | Chat of a signed-in customer S24: confirm cards, set card (UC15, UC16, UC31 4a), English, mobile, guest | network logs + screenshots | C4 |
| `agent-uitest7` | C5: COD orders for guest and customer, edge cases (UC07, UC09, UC10) | 13 checks true; findings in notes | `c5-checkout-orders.md` |
| `agent-uitest8a` | C5: cart quantity limit, checkout errors and retry | screenshots only | `c5-checkout-orders.md` |
| `agent-uitest8b` | C5 mobile: swatches, buy now, checkout layout, tap targets | 18 true, 2 false | `c5-checkout-orders.md` |
| `agent-uitest8c` | Page tour: home, list, product, cart, checkout with swatches and hover size bar | 25 true, 5 false | `c5-checkout-orders.md` |
| `agent-uitest8d` | Chat with `get_cart`, collapsed lookup cards, order placed from chat (ADR 0024) | request log + screenshots | ADR 0024 |
| `agent-uitest9` | C6: VietQR on the fake payOS: on time, late with stock, late without stock → refund, cancel from S08 (UC08, UC29) | 41 true, 4 false + 3 expected failures | `c6-vietqr-payment.md` |
| `agent-uitest10` | C7 scenario: Staff/Admin operations (UC19, UC20, UC23) | not run: needs an Admin login (owner-todo row 8) | `c7-staff-operations.md` |

The C8 (products), C9 (administration) and C10 (try-on) screens are covered by mocked Playwright tests and
the contract suite; their click tests wait for the Admin account (owner-todo row 8).
