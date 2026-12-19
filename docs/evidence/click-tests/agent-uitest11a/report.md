# Click test a: staff operations (UC19, UC20, UC23). Screenshots in shots/ of this folder.
Data: orders 2612190055 (guest COD, Bac Ninh by my script mistake), 2612190056 (customer uitest-a-79221516@example.com, COD, qty 2),
2612190057 (guest VietQR), 2612190058, 2612190059 (guest COD). Variant MR058-C1-M (Lulu Tee, Trang, M): stock before 30, after 30.

| Step | Expected | Seen | Shot |
| --- | --- | --- | --- |
| 1 guest | /login?next=%2Fadmin%2Forders | OK, no /api/v1/admin request; also /admin/inventory/ledger | A1-guest-redirect |
| 1 customer | / and no /admin request | OK for /admin, /admin/orders, /admin/refunds (0 requests). No notice shown (plan 5 says "with a notice") | A1-customer-redirect |
| 2 | sidebar, no shop header/chat; 1024 table scroll | Sidebar OK, no header, no chat. At 1024 the orders list also scrolls the whole page by 129 px | A2-admin-1440, 1024-orders-scrolled |
| 3 | search by code/phone/email; tab Cho xac nhan | OK (code 1 row, phone prefix 16 rows, e-mail 1 row, none 0 rows); tab has my 5 orders | B3-* |
| 4 | confirm dialog needs tick | Submit without tick blocked, no request; with tick CONFIRMED, timeline "Da xac nhan, boi Quan tri Mirra, Ghi chu: Da goi xac nhan khach", mail in outbox | B4-* |
| 5 | ship with tracking, deliver | SHIPPING + VD10TEST01 (mail has it), Cancel still shown; delivered: COD "Da thanh toan, Nhan luc", no buttons. No dialog on "Da giao thanh cong" | B5-* |
| 6 | customer order: confirm, ship, fail (reason), return | Confirm has no dialog; empty reason blocked; DELIVERY_FAILED mail has the reason; RETURNED; ledger +2 RETURNED, code 2612190056, Quan tri Mirra | C6-* |
| 7 | VietQR paid, cancel with banner | Banner in dialog; CANCELLED + payment REFUND_REQUIRED; ledger +1 ORDER_CANCELLED; mail with reason | D7-* |
| 8 | refunds: empty ref blocked; ref; mail; API twice | Blocked; FT10REFUND01 moves to tab "Da hoan tien" with ref and time; mail "Mirra da hoan tien"; detail shows ref; second API call 409 INVALID_TRANSITION | D8-* |
| 9 | low stock filter, count | Filter OK (147 of 1012 = DB). The count "SKU sap het: n" is missing | E9-low-stock |
| 10 | RECEIVE +5, -(stock+1), no note, -2 | 27->32; over-stock blocked in browser ("Ton sau dieu chinh khong duoc am"); no note blocked; -2 -> 30. Extra: RECEIVE -1/0/1.5/abc blocked, no request | E10-* |
| 11 | ledger by date, order link | Today filter OK, newest first, actor names; order link opens the right detail. Sidebar "So kho" without SKU: 422 | E11-* |
| 12 literal | tab 2 Cancel -> INVALID_TRANSITION | Cancel succeeded 200 (Admin may cancel CONFIRMED, plan table). Not a bug | F12-g3-tab2 |
| 12 variant | tab 1 cancel, tab 2 confirm | 409, red banner "Don hang khong o trang thai phu hop.", dialog closed, page reloaded as Da huy, no buttons | F12-g2-tab2 |
| 13 | cancel mail link shows Da huy + reason | Link has no token (ADR 0025 D2): S10 asks for e-mail; "Gui lai link" -> 202, new mail with token -> S10 "Da huy" + reason | F13-* |
