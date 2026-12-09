# Kịch bản click-test: đặt hàng COD (C5: UC07, UC09, UC10) trên dịch vụ thật

Web http://localhost:3000, core http://127.0.0.1:8000/api/v1, AI http://127.0.0.1:8001/ai/v1.
Headed Chromium qua Playwright (node trong web/, `@playwright/test`), hai viewport: 1440×900 và 390×844.
E-mail dev được ghi ra file trong `core_api/.outbox/` (không có SMTP).

Giới hạn: chỉ tạo tài khoản `uitest7-<timestamp>@example.com`; không ghi DB trực tiếp; không gọi AI chat quá 2 tin; không sửa mã nguồn.

## A. Khách lẻ (guest)
1. Mở /products?category=chan-vay, bấm một chấm màu, hover, bấm size → mini-cart. Mở /cart.
2. Bấm "Thanh toán (1)" → /checkout. Kỳ vọng: ô e-mail hiện; phí ship và tổng là "—" khi chưa chọn phường; COD chọn sẵn, VietQR mờ "sắp có".
3. Điền e-mail, họ tên, SĐT, chọn Tỉnh/Thành → Phường → nhập số nhà. Kỳ vọng: tóm tắt tự cập nhật phí ship sau ~0,5 s; đổi sang tỉnh xa (ví dụ TP HCM) thì phí tăng; tổng = tạm tính + phí (hoặc miễn phí nếu đủ ngưỡng, ghi lại ngưỡng hiển thị).
4. "Đặt hàng" → S09: mã đơn 10 số, tổng, câu thanh toán khi nhận hàng, gợi ý xem e-mail. Giỏ localStorage `mirra.cart` không còn dòng đã đặt. Chụp ảnh.
5. Mở file e-mail mới nhất trong `core_api/.outbox/` khớp e-mail vừa dùng: có mã đơn và link `/orders/<code>?token=…`. Mở link trong tab mới (context mới = chưa có sessionStorage): S10 hiện chi tiết đơn, URL đã bỏ `?token=`. Reload → vẫn xem được.
6. Trên S10: "Hủy đơn" → chọn lý do chip → xác nhận. Kỳ vọng: trạng thái Đã hủy, dòng lịch sử có ghi chú; có e-mail hủy trong `.outbox`.
7. Context mới hoàn toàn mở /orders/<code> không token → form "nhập email để nhận lại link"; gửi e-mail đúng → thông báo "Nếu email khớp, link đã được gửi"; kiểm `.outbox` có thư link mới; gửi e-mail sai → cùng thông báo, không có thư mới.

## B. Khách đã đăng nhập
8. Đăng ký `uitest7-…@example.com`, xác thực qua link trong `.outbox`, đăng nhập. Thêm 1 địa chỉ ở /account/addresses (mặc định).
9. Thêm 2 sản phẩm khác nhau vào giỏ (một cái qua "Mua ngay" trên trang sản phẩm → kỳ vọng vào thẳng /checkout với đúng 1 dòng được chọn; quay lại giỏ, chọn cả 2, "Thanh toán (2)").
10. /checkout: không có ô e-mail; địa chỉ mặc định được chọn sẵn; đổi sang "địa chỉ mới" rồi quay lại chọn sổ địa chỉ. Đặt hàng → S09 → "Xem đơn của tôi" → S18.
11. S18: các dòng, địa chỉ, thanh toán COD chưa trả, timeline 1 mốc "Chờ xác nhận", nút "Hủy đơn". /account/orders (S17): đơn mới nhất trên cùng, tab trạng thái lọc đúng, badge thanh toán. Giỏ /cart trống (dòng đã đặt bị xoá).
12. Hủy đơn trên S18 với "Khác" + lý do tự gõ. Kỳ vọng Đã hủy, ghi chú đúng, S17 tab "Đã hủy" có đơn.
13. Hỏi chat (đã đăng nhập, tối đa 2 tin): "Đơn gần nhất của mình thế nào?" → trợ lý gọi get_my_orders, nêu đúng mã và trạng thái Đã hủy. "Giỏ của mình đang có gì?" → trợ lý gọi get_cart và nói giỏ trống (hoặc đúng nội dung).

## C. Lỗi và biên
14. Hết hàng: chọn sản phẩm có tồn thấp (xem trang sản phẩm "Chỉ còn n"), đặt số lượng vượt tồn trong giỏ → ở /checkout dòng báo vấn đề và nút "Cập nhật giỏ"; nút Đặt hàng bị chặn tới khi sửa.
15. Giá đổi: không tự tái hiện được từ UI (cần Staff đổi giá) → ghi "bỏ qua", trừ khi tìm được cách hợp lệ không ghi DB.
16. Bấm "Đặt hàng" hai lần nhanh (double click) → chỉ một đơn được tạo (kiểm S17 hoặc số đơn trong .outbox).
17. 390 px: toàn bộ luồng A bước 2–4 trên mobile; thanh tóm tắt dính đáy, nút chat không che tổng tiền, không cuộn ngang.
18. Staff/Admin: không có tài khoản → bỏ qua.

## Báo cáo
Tiếng Việt: bảng Bước | Kỳ vọng | Kết quả | Ảnh; danh sách request core (route, status) cho các bước đặt/hủy/link; lỗi phát hiện (mức độ, cách tái hiện, file ảnh); chất lượng 2 câu trả lời chat. Ảnh lưu trong `shots/` của thư mục này.
