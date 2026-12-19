# Kịch bản click test C: quản trị (UC24–UC27, UC11 kiểm duyệt, UC28 trace)

Nguồn: docs/plans/c9-administration.md, docs/design/01-uc/UC24.md, UC26.md, UC27.md, UC28.md, B5 7-2.
Admin đăng nhập một lần; Staff ở context trình duyệt thứ hai.

## A. Khách hàng (UC24)
1. Đăng ký khách `uitest-c-<time>@example.com` ở /register (context khách) → thấy báo kiểm tra email; xác thực bằng link trong .outbox.
2. Admin mở /admin/customers → bảng có cột Khách hàng, Email, Trạng thái, Số đơn, Tổng chi, Đơn gần nhất, Tham gia.
3. Tìm theo email vừa tạo → đúng 1 dòng; tìm chuỗi không có → trạng thái rỗng rõ ràng; tìm theo tên một phần; tìm theo SĐT đầu số; bộ lọc "Hoạt động / Đã khóa"; URL giữ q/status.
4. Mở chi tiết khách → thấy thông tin, đơn theo trạng thái, 10 đơn gần nhất, nút "Xem mọi đơn", "Trace AI", nút Khóa.
5. Khóa không có lý do → bị từ chối bằng thông báo; khóa với lý do → trạng thái "Đã khóa", lý do hiện ra.
6. Khách (đang đăng nhập sẵn ở context khác) → phiên ngừng hoạt động (≤ 15 phút theo thiết kế; refresh token bị thu hồi → bị đăng xuất khi refresh); đăng nhập mới → báo tài khoản bị khóa.
7. Mở khóa → ACTIVE, lý do xoá; khách đăng nhập lại được.
8. Dòng của tài khoản không phải khách (Admin) không có ở danh sách khách; /admin/customers/<id admin> → không tìm thấy.

## B. Nhân viên (UC25)
9. /admin/staff: dòng Admin ghi "(Bạn)", không có cách khóa/hạ quyền chính mình (nút bị vô hiệu + chú thích).
10. "Mời nhân viên": thiếu email / email sai / họ tên trống → báo lỗi; email của khách đang có → EMAIL_TAKEN; mời `uitest-c-staff-<time>@example.com` vai trò Nhân viên → dòng INVITED, có trạng thái lời mời; file mail trong core_api/.outbox/.
11. Mở link trong mail → /set-password; mật khẩu yếu bị từ chối; mật khẩu hợp lệ → về /login; trạng thái trở thành Hoạt động.
12. Link dùng lại lần hai → bị từ chối.
13. Đăng nhập Staff (context 2): menu chỉ có Đơn hàng, Khách hàng, Sản phẩm, Hoàn tiền, Tồn kho, Sổ kho, FAQ; không có Báo cáo, Nhân viên, Cấu hình, Trace AI.
14. Staff vào trực tiếp /admin/staff, /admin/settings, /admin/reports, /admin/traces, /admin/traces/<id> → bị chặn (không thấy dữ liệu); API tương ứng trả 403 (đọc bằng trang).
15. Staff ở /admin/customers/<id>: xem được, KHÔNG có nút khóa/mở khóa (chỉ Admin).
16. Admin sửa nhân viên (đổi tên, vai trò) → lưu; đổi vai trò thu hồi phiên.
17. Admin khóa nhân viên (lý do) → trạng thái Đã khóa; Staff đang mở bị đăng xuất khi refresh/đăng nhập lại báo khóa; mở khóa → Hoạt động.

## C. Cấu hình (UC27)
18. /admin/settings: mọi nhóm mở được (Thử đồ AI, Ảnh của khách, Webcam, Ngân sách AI, Hạn mức chat, Kho, Đơn hàng, Vận chuyển, Bảng size).
19. Giá trị sai (âm, ngoài khoảng, chữ ở ô số, phụ phí/bậc phí sai) → từ chối với thông báo rõ.
20. Đổi MỘT giá trị vô hại (`order.guest_link_days`) → "Lưu" thành công, "Sửa lần cuối" hiện tên Admin; "Lịch sử" ghi giá trị cũ → mới, người sửa; đặt lại giá trị cũ; lịch sử có dòng thứ hai.
21. Lưu giá trị không đổi → không ghi lịch sử.

## D. Báo cáo (UC26)
22. /admin/reports: các preset; khoảng rỗng (tương lai) → 0 và không lỗi; khoảng ngược (từ > đến) → báo lỗi rõ; > 366 ngày → báo lỗi.
23. Doanh thu, số đơn, trạng thái đơn, top bán chạy so với SELECT trên DB (doanh thu chỉ tính DELIVERED: tiền hàng + ship, đơn tính theo created_at theo ngày Việt Nam).
24. Khối AI: có số liệu hoặc "Tạm thời không có dữ liệu"; xuất CSV nếu có (BOM, tên file).

## E. Trace (UC28)
25. /admin/traces: danh sách, lọc theo người dùng / thời gian / flagged; trang trống.
26. Chi tiết một hội thoại: tin nhắn, hành động, chi phí, cây span, liên kết Langfuse hoặc biểu ngữ không có trace; tin bị gắn cờ; kiểm tra không lộ dữ liệu cá nhân mà thiết kế yêu cầu ẩn (mật khẩu, token, email/SĐT, ảnh người).

## F. Kiểm duyệt đánh giá (UC11.2)
27. Nếu có tab "Đánh giá" ở /admin/products/[id]: ẩn/hiện một đánh giá — chỉ khi đã có đánh giá sẵn (tôi không tạo đơn).
