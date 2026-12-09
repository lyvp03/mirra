# Kịch bản click-test: thanh toán VietQR trên cổng payOS giả (C6: UC08, UC29)

Web http://localhost:3000, core http://127.0.0.1:8000/api/v1 (ENV=dev, PAYMENT_GATEWAY=fake). E-mail dev là file
trong `core_api/.outbox/`. Route dev chỉ có trên cổng giả: `POST /api/v1/dev/payos/pay {code, amount?, reference?}`
(giả lập payOS báo đã trả, chạy đúng webhook ký) và `POST /api/v1/dev/orders/expire {now?}` (chạy job hủy quá hạn
với thời điểm giả, ISO 8601). Job thật cũng chạy mỗi phút trong worker với hạn 15 phút.

Giới hạn: tài khoản chỉ `uitest9-<timestamp>@example.com`; không ghi DB trực tiếp; không gửi tin chat; không sửa mã.
Headless Chromium 1440×900, thêm một lượt 390×844 ở phần D.

## A. Khách lẻ trả đúng hạn
1. Thêm 1 sản phẩm vào giỏ, /checkout, điền e-mail + địa chỉ Hà Nội, chọn **VietQR** (kỳ vọng: radio bật được, có
   gợi ý "thanh toán trong 15 phút"), Đặt hàng. Kỳ vọng: chuyển tới `/checkout/payment/<code>` (S08).
2. S08: ảnh QR hiện; số tiền đúng tổng; "Nội dung chuyển khoản" = mã đơn, nút sao chép báo "Đã sao chép"; khối tài
   khoản (BIN 970422, số TK FAKE000<code>, MIRRA FAKE); link "Mở trang thanh toán payOS"; đồng hồ đếm ngược ~15:00
   giảm dần; nút "Hủy đơn". Ghi log request: `GET /orders/<code>/payment` (có X-Order-Token), `GET
   /orders/<code>/payment/stream` (SSE, header, không có token trên URL).
3. Gọi `POST /dev/payos/pay {"code": "<code>"}` bằng fetch từ Node (không qua trình duyệt). Kỳ vọng: trong ≤ 6 s S08
   tự chuyển sang `/checkout/success/<code>` với dòng "Đã thanh toán … qua VietQR"; e-mail "đã thanh toán, chờ xác
   nhận" trong `.outbox`; `GET /orders/<code>` (token) có `status AWAITING_CONFIRMATION`, `payment.status PAID`,
   `paid_at` khác null; lịch sử có 2 mốc.
4. Gọi lại `POST /dev/payos/pay` cùng `reference` cũ (nếu response bước 3 trả `reference`, dùng lại). Kỳ vọng:
   `outcome DUPLICATE`, không có e-mail mới, đơn không đổi.

## B. Quá hạn rồi trả muộn khi còn hàng
5. Đặt đơn VietQR thứ hai (sản phẩm còn nhiều hàng). Mở S08, không trả. Gọi `POST /dev/orders/expire {"now":
   "<giờ hiện tại + 16 phút, ISO, có múi giờ>"}`. Kỳ vọng: response `expired ≥ 1`; S08 hiện "Đơn đã hủy" (qua
   stream) hoặc sau refetch; `GET /orders/<code>` là `CANCELLED`, lịch sử có ghi chú "Quá hạn thanh toán"; e-mail
   hủy trong `.outbox`; tồn kho của biến thể trả lại (so `GET /products/<slug>` trước/sau nếu có `low_stock` hoặc
   bỏ qua nếu không đo được).
6. Gọi `POST /dev/payos/pay` cho đơn vừa hủy. Kỳ vọng: `outcome LATE_PAID_REOPENED`; đơn thành `AWAITING_CONFIRMATION`,
   `payment PAID`, lịch sử có "Thanh toán đến muộn, mở lại đơn"; e-mail "trả muộn, đã mở lại" trong `.outbox`.

## C. Quá hạn, trả muộn khi hết hàng → hoàn tiền
7. Tìm biến thể còn đúng 1 chiếc (trang sản phẩm "Chỉ còn 1"; thử vài slug hoặc đọc `GET /products/<slug>` tuần tự,
   nghỉ 300 ms giữa các request để không bị 429). Đặt đơn VietQR A với nó, không trả, hết hạn bằng route dev (đơn
   hủy, hàng trả lại). Đặt đơn COD B mua nốt chiếc đó (khách khác). Gọi `POST /dev/payos/pay` cho A. Kỳ vọng:
   `outcome LATE_PAID_REFUND`; A vẫn `CANCELLED`, `payment.status REFUND_REQUIRED`; e-mail báo sẽ hoàn tiền. Nếu
   không tìm được biến thể còn 1 trong 3 phút, ghi "bỏ qua" và nêu lý do.

## D. Hủy từ S08, khách đăng nhập, mobile
8. Khách đăng nhập (đăng ký + xác thực qua `.outbox`): đặt VietQR từ giỏ, S08 → "Hủy đơn" → chip lý do → xác nhận.
   Kỳ vọng: S08 hiện trạng thái đã hủy, `GET /orders/<code>` `CANCELLED`, /account/orders tab Đã hủy có đơn, S17 không
   còn nút "Thanh toán ngay".
9. Khách đăng nhập đặt VietQR nữa, đóng S08, mở /account/orders: thẻ có "Thanh toán ngay" → quay lại S08 đúng đơn;
   S18 cũng có nút; `POST /dev/payos/pay` → S18 reload hiện Đã thanh toán.
10. 390×844: lặp bước 1–3 cho khách lẻ. Kỳ vọng: không cuộn ngang (`scrollWidth ≤ 390`), QR vừa khung, các nút
    chính ≥ 44 px, đếm ngược đọc được, chuyển S09 khi trả.
11. Mở S08 với `?from=payos` (thêm vào URL một đơn đang chờ): hiện "Đang kiểm tra thanh toán…" tới khi có sự kiện
    đầu tiên rồi về trạng thái bình thường.
12. Webhook sai chữ ký: gửi `POST /api/v1/payments/payos/webhook` với body JSON bất kỳ có `signature: "x"`. Kỳ vọng
    400 `INVALID_SIGNATURE`. Webhook sai số tiền: lấy body thật qua route dev không được (dev tự gửi); bỏ qua nếu
    không có cách hợp lệ.

## Báo cáo
Tiếng Việt: bảng Bước | Kỳ vọng | Kết quả | Ảnh (đường dẫn tuyệt đối); request core cho các bước 1–9 (route, status,
outcome); lỗi với mức độ và cách tái hiện; thời gian từ lúc gọi route dev tới lúc S08 đổi trạng thái; những gì chưa
test được và lý do. Ảnh trong `shots/` của thư mục này.
