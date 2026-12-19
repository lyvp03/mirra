# Click-test evidence (C1–C9), 2026-12-02 → 2026-12-19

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
| `agent-uitest10` | C7 scenario: Staff/Admin operations (UC19, UC20, UC23) | scenario only; run on 2026-12-19 as `agent-uitest11a` | `c7-staff-operations.md` |
| `agent-uitest11a` | C7 as Admin, with the scenario of `agent-uitest10`: orders, refunds, stock, ledger | 9 steps passed, 4 in part | `c7-staff-operations.md` |
| `agent-uitest11b` | C8 as Admin: products, variants, photos, try-on switch, prices, promotions, FAQ (UC17, UC18, UC21, UC22) | about 85 checks; the AI draft's answer was not observed | `c8-products-prices.md` |
| `agent-uitest11c` | C9 and A12 as Admin and Staff: customers, staff, settings, reports, traces (UC24–UC28) | 37 passed, 6 small findings, 3 not tested | `c9-administration.md` |

## Findings of 2026-12-19 and what became of them

| Finding | Run | Outcome |
| --- | --- | --- |
| "Sổ kho" from the menu answered 422: core wanted a variant | a, c | fixed: without `variant_id` core lists every variant |
| A01 had no filter by payment status, method and day | a | fixed |
| "Đã giao thành công" and "Đã hoàn hàng về kho" ran at the first press | a | fixed: each asks once more |
| A05 had neither the count of low SKUs nor the category filter | a | fixed |
| A Customer sent away from `/admin` was not told why | a | fixed |
| An empty ledger showed the variant's id | a | fixed |
| At 1024 px the orders page scrolled sideways | a | fixed |
| AI draft: after picking 5 photos the button said "Chọn ít nhất 1 ảnh" | b | fixed |
| A price written "12.5" was saved as 125đ | b | fixed: refused |
| Try-on without a reference photo said the same thing twice | b | fixed |
| A product, customer or conversation that does not exist offered "Thử lại" | b, c | fixed |
| A long lock reason ran out of the page | c | fixed |
| The CSV called the customers who tried "Lượt thử đồ" | c | fixed: the words of the screen |
| A refused report period said "Đang hiển thị tháng này" over another period | c | fixed |
| Trace costs showed `CHAT`, `GUARDRAIL`; a wrong user id in the address was ignored in silence | c | fixed |
| Leaving the product editor with unsaved text does not warn | b | open: not in the plan |
| A locked customer can still write for up to 15 minutes (until the access token ends) | c | as planned (C9 section 3, rule 2) |
| Not tested: reviews moderation with real reviews, the AI block while ai_service is down | c | open |

The C10 try-on screens are covered by mocked Playwright tests and the contract suite.
