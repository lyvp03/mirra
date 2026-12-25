# ADR 0052: a dashboard opens the back office

- Status: **accepted** (owner, 2026-12-25: "màn hình admin đầu tiên phải là dashboard hiện các thông tin"; the choices
  below are the owner's answers of the same day).
- Context: B8 "Danh sách màn hình" (A01-A12, no dashboard), B5 3-4 (reports are the Admin's), B1 UC26 (revenue is
  delivered orders only); plan C9 decisions D16 and D24; ADR 0015, 0038, 0042, 0047.

## Context

`/admin` opened on the orders list (A01), and signing in without a page to return to sent Staff and Admin to the shop's
home page. The sales were on A10 and what waits for staff was spread over A01, A05 and the refunds.

The demo data could not fill a dashboard either: `seed-demo` made delivered orders only, none of them newer than a week,
and a second run added nothing.

## Decision

1. **A screen "Tổng quan" at `/admin`**, first in the sidebar. A10 stays as it is, for any period and the CSV; the
   dashboard links to it.
   - *Việc cần xử lý*: orders to confirm, failed deliveries, refunds to make (Admin), variants running low. Each count
     links to its list.
   - *Doanh số* (Admin): revenue, orders placed, orders delivered and average order for today, 7 or 30 days (the
     default), each against as many days just before; revenue by day, orders by status, the five best sellers.
   - The AI figures stay on A10.
2. **Staff get the first part**, with the newest rows of each list. Core still refuses them the reports.
3. **Revenue is A10's**: delivered orders, by the day they were placed. The latest days are therefore low until their
   orders arrive, and the chart says so. For "today" the chart shows the last 7 days, as one day is no line.
4. **No new endpoint.** The counts are the `total` of the lists; the sales are `GET /admin/reports/summary`, asked for
   the period and for the one before. The screen refreshes every 30 seconds, like the column of ADR 0042.
5. **Recharts** draws the three charts. This replaces D24 (no chart library) for this screen; A10 keeps its plain bars.
   The library is downloaded with the dashboard only. Each chart has its numbers beside it, in a legend or a table. The
   eight statuses are drawn as five parts, in colors checked for color blindness.
6. **Signing in** without `?next=` takes Staff and Admin to `/admin`; Customers still go to the shop.
7. **`seed-demo` can run again** (amends ADR 0038, item 4):
   - every run fills the time from the newest demo order until now, in every status staff work with except
     `AWAITING_PAYMENT`, which the expiry job would cancel;
   - demo orders still open after four days are delivered;
   - orders that are open take their stock with a ledger row, so cancelling or returning one gives back what it took,
     and they never bring a variant near the low-stock threshold;
   - a run within an hour of the newest demo order adds nothing.

## Consequences

- Before the defence, run `workers seed-demo` again (on the server `./deploy.sh demo`), or the recent days are empty.
- Demo orders can now be confirmed, shipped or cancelled by hand. The mail this sends goes to
  `customerNN@demo.mirra.example`, a reserved domain that receives nothing.
- The demo part of the revenue still grows with each run (ADR 0038, Consequences).
- The dashboard asks for up to three summaries, and each asks ai_service for its usage, which the screen does not show.
