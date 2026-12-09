# UI test scenario: Mirra web shop (uitest2, 2026-12-02)

Target: http://localhost:3000 (web), core-api :8000 (dev DB, 193 products, 20 FAQs), ai_service :8001 (real OpenAI chat).
Sources: UC01, UC02, UC03, UC05, UC21 (B1), UC15 (B1 2-3, 6-2: guest 20 messages/session), plans C1/C2/C3,
ADR 0016-0018, `web/messages/vi.json`, mockups S01-S04b, S11-S14, S24, S25, mobile (08.5).
Browser: Playwright Chromium, headed, slowMo 150, window 1366x728, viewport 1350x620 (desktop) or 390x844 (mobile).
Each step: PASS/FAIL + screenshot `shots/<flow>-<nn>.png`.

API reference numbers (GET /api/v1/products total): all 193; Áo (3 top categories) 64 (51+7+6); Quần 18; Chân váy 25;
Đầm & váy liền 73; Jumpsuit 0; Áo khoác 2; Giày dép 3; Túi xách 8; Sale (on_sale) 50; try_on 182; in_stock 193;
colour Đen 36 (Đen + sale 9). Test product: `venus-maxi-dress` "Đầm Lụa Yếm Xếp Nếp Đuôi Cá", 1.170.000đ, colours
Đen/Vàng đồng/Hồng, low stock Đen S=2, Đen M=1.

## Flow 1. Catalog, desktop (UC05, plan C2 section 4, ADR 0016)
1. Open `/`. Expected: hero "Dịu dàng mùa lạnh", sections "Mới", category rows, photos load, no sideways scroll, no console errors.
2. Click each header menu entry (Mới, Áo, each category, Sale). Expected: H1 = entry name; count "N sản phẩm" equals the API total
   (Mới/Tất cả 193, Áo 64, Sale 50 ...). Jumpsuit 0 → empty state "Danh mục này chưa có sản phẩm." (if listed).
3. On "Áo": open "Tất cả bộ lọc", choose colour Đen, size M, lower max price, "Còn hàng"; "Xem kết quả". Expected: count = API with
   same params; chips "Màu: Đen", "Size: M", price chip; URL keeps category.
4. Remove one chip (Bỏ lọc ...). Expected: that filter only disappears, category kept.
5. "Xóa tất cả" on chips. Expected: all filters gone but category (menu page) and sort kept (heading still "Áo").
6. Drawer "Xóa lọc". Expected: same, keeps menu page and sort.
7. Same on Sale: set sort, filter, Xóa tất cả → still "Sale", sort kept, count 50.
8. Toggles "Đang giảm giá" and "Có thử đồ AI" on all products: counts 50 / 182 (API).
9. Sorting: "Giá thấp đến cao" → first card cheapest effective price per API; "Giá cao đến thấp".
10. "Xem thêm sản phẩm" → 48 cards, "Đã xem 48 / 193 sản phẩm", place kept.
11. Empty result (e.g. Quần + filters with no match, or `q=xyzxyz`) → "Không tìm thấy sản phẩm", "Bỏ bộ lọc" and the assistant
    suggestion "Hoặc hỏi Mirra..." (UC05 1a) with a way into the chat.
12. Search overlay: "dam" (no accents) → preview "N kết quả cho "dam"" equal to API total (75); Enter → list "Kết quả cho "dam"".
13. Search a 90-letter word → "Không tìm thấy..." with no sideways scroll, text wraps in overlay and on the results page.
14. Product page venus-maxi-dress: price, colours; click another colour → photos change; gallery 2 columns fits the window height
    (no photo cut by the fold more than expected); sizes, sold-out struck; size S Đen → "Chỉ còn 2 sản phẩm size S màu Đen".
15. Size guide drawer: table, "Cách đo", close with Esc; accordions open/close; related "Có thể bạn sẽ thích" (6 cards, same category).
16. Colour filter → card and product page show that colour (e.g. list filtered Hồng → card photo is the pink one, product page
    opens with Hồng selected).
17. `/products/khong-co-san-pham` → 404 "Không tìm thấy trang", link home.

## Flow 2. Accounts (UC01, UC02, UC03, plan C1, mockups S11-S14)
1. `/register` submit empty → errors under fields, first invalid field focused and scrolled into view; terms error.
2. Invalid e-mail `a..b@example.com` → "Email chưa đúng định dạng." (or refused by API) — never accepted.
3. Password mismatch / too short → messages from vi.json.
4. Register `uitest2-<t>@example.com` on a 620 px high window → panel "Kiểm tra hộp thư của bạn" visible and focused, shows e-mail,
   header shows the user (signed in, plan C1 item 7).
5. "Gửi lại email" → "Đã gửi lại email..." ; second mail in outbox.
6. Go home → banner "Email của bạn chưa được xác thực..." visible.
7. Open link from outbox → "Email đã được xác thực"; banner gone.
8. Open same link again → "Link xác thực đã hết hạn" with alreadyVerified text (signed in).
9. Reload → still signed in. Second tab: signed in; sign out in tab 1 → tab 2 shows "Đăng nhập".
10. Register again with the same e-mail → "Email này đã có tài khoản. Đăng nhập, đặt lại mật khẩu..." at the field.
11. Wrong password → "Còn 4 lần thử..." countdown (on own account; then right password to reset? A reset clears count).
12. Made-up e-mail `uitest2-lock-<t>@example.com`: 5 wrong → 5th says "tạm khóa 15 phút"; 6th → locked message with time and reset link.
13. Forgot password → "Nếu email có tài khoản..." ; outbox link → "Đặt mật khẩu mới", mismatch error, save → "Đã lưu mật khẩu mới".
14. Sign in with old password → refused; with new → signed in. Reset link reused → "Link đặt lại không dùng được".

## Flow 3. FAQ page /faq (UC21, ADR 0017, mockup S25)
1. Footer "Câu hỏi thường gặp" → `/faq`, H1 "Hỏi trợ & chính sách", sections FAQ and POLICY; counts = API (`GET /faqs`).
2. Questions and policies open and close (details).
3. Shipping answer mentions distance tiers 18.000đ ... 40.000đ and free from 499.000đ within 30 km / 799.000đ anywhere; no flat 30.000đ.
4. "Chính sách" footer link → `/faq#policies` scrolled.
5. Guest sees "Không tìm thấy câu trả lời? Hỏi Mirra..." with button; signed in → no chat, box hidden.

## Flow 4. Chat as guest (UC15, plan C3 section 6, mockup S24) — at most 5 messages
Planned messages:
- M1 (product page venus-maxi-dress, chip) "Mẫu này còn màu và size nào?" → answer lists Đen/Vàng đồng/Hồng and sizes consistent with page.
- M2 (size guide → "Hỏi Mirra về size") "Mình cao 158 cm, nặng 48 kg" → size from the chart of this product.
- M3 (home, chip) "Phí giao hàng tính thế nào?" → tiers by distance, free 499.000đ/30 km, 799.000đ; not flat 30.000đ.
- M4 (home, typed) "Tìm chân váy màu đen dưới 800 nghìn" → product cards, links open real product pages, prices equal.
- M5 (mobile, full-screen chat, chip) "Chính sách đổi trả thế nào?" → 7 days.
Steps: launcher "Hỏi Mirra" visible for guest; panel opens beside the page (desktop), greeting, chips; "Đang hỏi về: <product>" on
product page; streamed answer (typing/tool status then text); product cards link to `/products/<slug>` that exist; reload keeps
the conversation (no new message); signed in → launcher hidden.

## Flow 5. Mobile 390x844 (mockups 08.5)
Home, menu drawer (Mở menu danh mục), list + "Lọc" drawer, search, product page, chat full screen (M5), FAQ, sign in/out;
measure sideways overflow on every screen.

## Flow 6. Language switch VI/EN
Footer switch to English on home, list, product, FAQ, login, chat panel; texts from en.json; switch back to VI.
