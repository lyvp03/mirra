# Báo cáo click test C (quản trị) — 2026-12-19

Scripts: c/*.mjs; ảnh: c/shots/. Kịch bản: c/scenario.md. Tài khoản tạo: uitest-c-1797679164652@example.com (khách, ACTIVE),
uitest-c-staff-1797679164652@example.com (STAFF, LOCKED), uitest-c-staff2-1797679164652@example.com (STAFF, LOCKED).

| # | Bước | Kết quả |
|---|---|---|
| 1 | Đăng ký khách ở /register | ĐẠT (hiện "Kiểm tra hộp thư", tự đăng nhập) |
| 2 | /admin/customers: cột, tìm theo email / tên (không phân biệt hoa thường) / SĐT đầu số / chuỗi không có (trạng thái rỗng) / lọc Hoạt động-Đã khóa | ĐẠT |
| 3 | q dài 101 ký tự | API trả 200 rỗng, không báo lỗi (kế hoạch nói q ≤ 100) — nhỏ |
| 4 | Chi tiết khách: đơn theo trạng thái, 10 đơn, "Xem mọi đơn" (/admin/orders?q=email), "Trace AI của khách" (/admin/traces?user_id=) | ĐẠT |
| 5 | Khóa không lý do / chỉ khoảng trắng | ĐẠT (từ chối, thông báo "Bạn chọn hoặc nhập lý do." — chữ "chọn" thừa) |
| 6 | Khóa có lý do (255 ký tự) | ĐẠT về chức năng; LỖI bố cục: lý do dài không ngắt dòng, tràn khỏi banner và trang (a5-locked-detail.png) |
| 7 | Khách bị khóa: refresh cookie cũ → về /login; đăng nhập mới → "Tài khoản đang bị khóa." (403) | ĐẠT |
| 8 | Trang khách đang mở khi bị khóa: chuyển trang trong app và "Lưu thay đổi" hồ sơ vẫn thành công (token truy cập còn hạn ≤15 phút); tải lại trang → bị đăng xuất | Đúng kế hoạch (rule 2) nhưng khách bị khóa vẫn ghi được trong cửa sổ đó — ghi nhận |
| 9 | Mở khóa → ACTIVE, lý do xoá, khách đăng nhập lại được | ĐẠT |
| 10 | /admin/customers/<id Admin> → "Chưa tải được dữ liệu. Không tìm thấy nội dung bạn cần. [Thử lại]" (404 đúng, nhưng hiện như lỗi tải + nút Thử lại) | nhỏ |
| 11 | Khách / khách vãng lai vào /admin* | ĐẠT (về / ; về /login?next=) |
| 12 | /admin/staff: dòng Admin "(Bạn)", nút Khóa vô hiệu + chú thích; hộp Sửa chặn đổi vai trò của mình; không có đường nào khóa Admin | ĐẠT (không gửi lệnh khóa Admin) |
| 13 | Mời: trống, email sai, tên 101 ký tự, SĐT sai, email của khách, email Admin → từ chối đúng thông báo (EMAIL_TAKEN 409) | ĐẠT |
| 14 | Mời nhân viên hợp lệ → dòng "Đã mời", hạn 24 h, file mail trong .outbox | ĐẠT |
| 15 | Gửi lại lời mời → mail mới; link cũ bị từ chối khi gửi | ĐẠT |
| 16 | /set-password: trống, <8 ký tự, không khớp → báo lỗi; "password" (8 ký tự) được chấp nhận (chỉ kiểm độ dài, đúng B5) ; link đã dùng/rác/không token → "Link mời không dùng được" | ĐẠT |
| 17 | Staff đăng nhập (context 2) → /admin/orders; menu: Đơn hàng, Khách hàng, Sản phẩm, Tồn kho, Sổ kho, FAQ | ĐẠT |
| 18 | Staff mở trực tiếp /admin/staff, settings, reports, traces, traces/<id>, refunds → "Mục này chỉ dành cho Admin." không có dữ liệu; API (curl, token Staff) 403 cho staff/settings/history/reports/export/refunds/lock/PUT settings/ai conversations; customers & reviews 200 | ĐẠT |
| 19 | Staff ở chi tiết khách: xem được, không có nút Khóa; không thấy "Trace AI của khách" | ĐẠT |
| 20 | Sửa tên → lưu, không thu hồi phiên; đổi vai trò Staff→Admin→Staff → Staff bị đăng xuất, đăng nhập lại thấy menu mới/cũ (D8) | ĐẠT |
| 21 | Khóa Staff (không lý do cũng được) → đang mở chuyển trang được, tải lại → /login; đăng nhập → "Tài khoản đang bị khóa."; mở khóa → đăng nhập được | ĐẠT |
| 22 | Mời staff2, khóa, mở khóa → quay về "Đã mời" + mail mới (D5) | ĐẠT |
| 23 | /admin/settings: 9 nhóm (8 nhóm + Bảng size) neo đúng | ĐẠT |
| 24 | Giá trị sai trên order.guest_link_days (-1, 0, 31, 999, 7.5, abc, rỗng) → báo ngay trong ô, nút Lưu bị khóa; API trực tiếp: 422 INVALID_SETTING_VALUE, VALIDATION_ERROR (field thừa/thiếu), 404 UNKNOWN_SETTING | ĐẠT |
| 25 | Các editor khác (retention, ngân sách, webcam giây, road_factor, bậc phí, phụ phí cân, free_rules, kho, chat) gõ sai → báo "Nhỏ nhất…/Lớn nhất…", Lưu khóa; KHÔNG bấm Lưu; DB không đổi | ĐẠT |
| 26 | Bậc phí đầu = 30 (không tăng dần): client vẫn bật Lưu; core có kiểm (domain/settings.py:75) nhưng KHÔNG gửi thử để khỏi đụng phí ship | chưa test phía server |
| 27 | Đổi order.guest_link_days 7→10→8, đặt lại 7; "Sửa lần cuối" = Quản trị Mirra; Lịch sử: 4 dòng (Hệ thống, rồi 3 dòng Quản trị Mirra, trước/sau đúng); lưu giá trị không đổi → nút Lưu khóa | ĐẠT; DB cuối = 7, toàn bộ core.settings giống hệt trước |
| 28 | "Khôi phục mặc định" điền ô, chờ Lưu | ĐẠT |
| 29 | /admin/reports: mặc định, 7 ngày, 30 ngày, tháng này, tháng trước, 1 ngày, 365 ngày, tương lai (0đ, "—", không lỗi) | ĐẠT |
| 30 | Khoảng ngược / >366 / rác qua URL → thông báo + hiện tháng này | ĐẠT |
| 31 | Khoảng >366 qua form sau khi đang xem khoảng khác: thông báo ghi "Đang hiển thị tháng này" nhưng màn vẫn là khoảng cũ (01/02–10/02) (f1-form-over.png) | nhỏ |
| 32 | So số liệu với SELECT: doanh thu 420.000đ (1 đơn DELIVERED 390.000 + ship 30.000), 26 đơn, 13/1/1/11 theo trạng thái, doanh thu từng ngày, top = Lulu Tee 1 / 390.000, chi phí AI 1,8235 USD theo ngày và theo tính năng, 213 phiên chat (202 khách), webcam 223 s, thử đồ 1 ảnh + 1 video | ĐẠT (đơn đang bị agent khác đổi trạng thái, đối chiếu lại từng lần) |
| 33 | Xuất CSV: tên mirra-bao-cao-2026-12-01_2026-12-19.csv, có BOM, 4 phần | ĐẠT; nhãn "Lượt thử đồ" trong CSV = số khách đã thử (1), trên màn = số lượt (2) — nhỏ (core_api/src/core_api/services/reports.py:111) |
| 34 | Khối AI khi ai-service không phản hồi ("Tạm thời không có dữ liệu") | chưa test (không được dừng dịch vụ) |
| 35 | /admin/traces: 389 hội thoại, phân trang; lọc user_id, từ/đến ngày, flagged (26), UUID sai trên form → "Mã người dùng có dạng UUID."; rỗng → "Không có hội thoại nào." | ĐẠT; user_id sai trong URL bị bỏ qua lặng lẽ và hiện tất cả; khoảng ngược cho kết quả rỗng không giải thích — nhỏ |
| 36 | Chi tiết hội thoại: tin nhắn, cờ INPUT_INJECTION, thao tác chờ xác nhận (add_to_cart CONFIRMED), chi phí, cây span, link Langfuse (target=_blank, noopener); hội thoại cũ: banner "Chưa đọc được Langfuse"; id không tồn tại → 404 | ĐẠT; bảng chi phí hiện CHAT/GUARDRAIL tiếng Anh (màn báo cáo thì dịch) — nhỏ |
| 37 | Dữ liệu cá nhân trong trace: quét 20 trang chi tiết + JSON API: không email, JWT, bearer, khoá, guest_session_id; khách vãng lai hiện "Khách vãng lai"; SĐT 0900000099 do khách tự gõ hiện nguyên văn trong tin nhắn (thiết kế B4/B7 cho Admin xem chat_messages; chỉ span Langfuse được che) | ĐẠT, có ghi chú |
| 38 | Duyệt đánh giá (A04 tab "Đánh giá") | chỉ thấy trạng thái rỗng; chưa test ẩn/hiện vì core.reviews rỗng và đơn DELIVERED duy nhất là của khách vãng lai |
| 39 | (ngoài phần của tôi) Sổ kho /admin/inventory/ledger mở từ menu → "Chưa tải được dữ liệu. Thông tin chưa hợp lệ." (core 422: thiếu variant_id; web không gửi) | LỖI, cả Admin lẫn Staff |
