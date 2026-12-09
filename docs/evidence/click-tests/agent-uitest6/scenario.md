# Kịch bản kiểm thử UI: chat Mirra của khách đã đăng nhập (S24, UC15 / UC16 / UC31 4a)

Nguồn: B1 2-3 (phân rã chat), B1 5-4 (activity trợ lý xác nhận thao tác ghi, UC15/UC16),
01-uc/UC31.md (4a), B5 5-2 (contract SSE, lỗi), plan C4 mục 5 (S24, thẻ xác nhận, thẻ set) và mục 6,
ADR 0021 (khoản 2, 4, 5), `web/messages/vi.json` (`chat.*`), `web/e2e/chat-customer.spec.ts` (selector).
Mockup S24 = `mockups_decoded/08.3/page04.html` (đóng gói bằng JS, không đọc được nội dung tĩnh; ảnh chụp
`08.3_page01.png` là S21, không phải S24, nên chỉ dùng được tên màn hình).

## Selector (từ spec e2e)
- Nút mở: `button[name="Hỏi Mirra"]` (EN: "Ask Mirra"); dialog `role=dialog name="Mirra"`;
  ô nhập `textbox name="Nhắn cho Mirra"`; transcript `role=log name="Nội dung trò chuyện"`.
- Thẻ xác nhận: `region name="Cần bạn xác nhận"`; text "hết hạn sau N phút"; nút "Hủy" / "Xác nhận";
  trạng thái "Đã xác nhận." / "Đã hủy." / "Chưa thực hiện được thao tác này." /
  "Thẻ đã hết hạn vì bạn đã gửi tin nhắn mới." / lỗi `ACTION_EXPIRED`; nút "Xem giỏ hàng".
- Thẻ set: `region name="Set phối đồ i/n"`; "Cả set: <tổng>"; nút "Thêm cả set" → combobox "Size <tên>" →
  nút "Thêm vào giỏ" → "Đã thêm cả set vào giỏ." (hoặc "Đã thêm a/b món.").
- Giỏ ở header: `button name=/Giỏ hàng, (chưa có sản phẩm|N sản phẩm)/`; trang `/cart`.
- Chuyển ngôn ngữ: `group name="Ngôn ngữ"` ở footer, nút "English" / "Tiếng Việt".

## Lưu trữ
Thẻ đang chờ được giữ trong `localStorage["mirra.chat.u.<user_id>"].action` cho tới `expires_at`
(plan C4 mục 5, `web/src/lib/chat/storage.ts`).

## Các luồng

| # | Bước | Kỳ vọng | Căn cứ |
| --- | --- | --- | --- |
| A1 | Đăng ký `uitest6-<time>@example.com` qua /register | Trang "Kiểm tra hộp thư của bạn"; thư trong `.outbox` | UC01 |
| A2 | Mở link xác thực từ thư | "Email đã được xác thực" | UC01 |
| A3 | Đăng nhập qua /login | Về trang chủ, menu tài khoản có tên; response `POST /auth/login` có `access_token` | UC02 |
| B1 | Khách đã đăng nhập thấy nút "Hỏi Mirra"; mở lần đầu | Panel mở, lời chào, ô nhập bật; mạng: `GET /chat/conversations` (Bearer) rồi `POST /chat/conversations` (tạo mới) hoặc `GET .../messages` (tiếp tục); KHÔNG có `POST /chat/guest-sessions`; không header `x-guest-session` | plan C4 §5, B5 5-2 (1) |
| B2 | Guest trong context mới thấy nút chat (không gửi gì) | Nút "Hỏi Mirra" hiện | B1 2-3 (Guest là tác nhân UC15) |
| M1 | "Thêm Poppy Skirt màu Đen size M vào giỏ" | SSE: tool.start/end `add_to_cart` → `action.pending`; thẻ "Cần bạn xác nhận" có tóm tắt đúng món, đếm ngược (~10 phút), Hủy / Xác nhận | UC16, B5 5-2 (3) |
| M1b | Bấm Xác nhận | `POST /chat/actions/{id}/confirm` 200 SSE; `action.result` CONFIRMED ok=true; thẻ "Đã xác nhận.", hết nút, có "Xem giỏ hàng"; câu trả lời tiếp stream; header giỏ = 1; `/cart` có Poppy Skirt Đen M x1; `GET /cart` (bearer) khớp | UC16, ADR 0021 (2), plan C4 §5 |
| M1c | Reload, mở lại chat | Thẻ đã quyết định không còn; lịch sử tin nhắn còn (từ `GET .../messages`) | spec e2e |
| M2 | Yêu cầu thêm món khác (vd "Thêm Daisy Skirt size S vào giỏ") → thẻ → reload trước khi quyết định → thẻ vẫn còn (từ localStorage) → bấm Hủy | Thẻ về sau reload; `POST .../reject` 200; "Đã hủy."; giỏ không đổi (vẫn 1 dòng) | UC16 (B9), plan C4 §5 |
| M3 | "Phối đồ với Aurelia Top màu Đỏ" | `tool suggest_outfit`; 1–3 thẻ "Set phối đồ i/n": 2 món (1 trên + 1 dưới), ảnh, tên, giá từng món, "Cả set: …", lý do; nút "Thêm cả set"; không có nút "Thử" (C10) | UC31 bước 3–4, ADR 0021 (5) |
| M3b | "Thêm cả set" → chọn size → "Thêm vào giỏ" | `PUT /cart/items/{variant}` ×2 tới core (không qua ai_service); "Đã thêm cả set vào giỏ."; giỏ +2 dòng; `GET /cart` khớp | UC31 4a |
| M4 | (tùy chọn) "Giỏ của mình đang có gì?" | Trả lời đúng các dòng trong giỏ (tool đọc giỏ, không cần xác nhận) | ADR 0021 |
| E1 | Hết hạn thẻ: chỉ chờ nếu đếm ngược < ~2 phút, không thì bỏ qua | Thẻ báo hết hạn, mất nút | B5 5-2 `ACTION_EXPIRED` |
| R1 | Mobile 390×844: mở chat có thẻ | Panel full màn hình, không cuộn ngang (`scrollWidth <= clientWidth`) | M-Chat, spec e2e |
| R2 | Chuyển EN ở footer rồi mở chat | Nút "Ask Mirra", dialog "Mirra", thẻ "Please confirm"/"Outfit i/n" bằng EN | web/CLAUDE.md (mọi chuỗi có 2 ngôn ngữ) |
| S1 | Staff/Admin không thấy chat | Chỉ làm nếu có tài khoản sẵn không cần ghi DB → nếu không, bỏ qua | ADR 0021 (4) |

Giới hạn: tối đa 5 tin nhắn chat (M1, M2, M3, + tối đa 2 tùy chọn); không gửi lại tin lỗi; đăng nhập có nhịp
(20/phút/IP dùng chung).
