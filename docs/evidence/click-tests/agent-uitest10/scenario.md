# Kịch bản click-test: vận hành Staff/Admin (C7: UC19, UC20, UC23)

Web http://localhost:3000, core http://127.0.0.1:8000/api/v1 (ENV=dev, cổng payOS giả, route dev `POST /dev/payos/pay
{code}`, `POST /dev/orders/expire {now}`). E-mail dev là file trong `core_api/.outbox/`. Màn admin chỉ desktop
(1440×900); kiểm 1024×768 một lượt.

Tài khoản Admin test: `uitest10-admin@example.com`, mật khẩu ghi trong `account.json` của thư mục này (agent chính đã
tạo bằng `core-worker create-admin`). Khách: `uitest10-<ts>@example.com` hoặc khách lẻ. Không ghi DB trực tiếp, không gửi
chat, không sửa mã. (Chưa có cách tạo tài khoản Staff qua giao diện trước C9; quyền riêng của Staff đã có test API.)

## A. Chặn quyền
1. Khách lẻ mở /admin/orders → chuyển /login?next=%2Fadmin%2Forders. Khách đăng nhập (Customer) mở /admin → về /, không có
   request /admin/* nào.
2. Admin đăng nhập → /admin → /admin/orders; sidebar có Đơn hàng, Hoàn tiền, Tồn kho, Sổ kho; không có header cửa hàng, không
   có nút chat; 1024 px cuộn ngang trong bảng, không vỡ khung.

## B. Đơn COD của khách lẻ: xác nhận cần gọi điện → giao → đã giao
3. Khách lẻ đặt một đơn COD (Hà Nội). Admin tìm đơn bằng ô tìm kiếm theo mã, theo SĐT và theo e-mail; tab "Chờ xác nhận" có đơn.
4. Mở chi tiết: nút theo `actions` (Xác nhận, Hủy); bấm Xác nhận → hộp thoại bắt buộc tick "Đã gọi điện xác nhận"; bỏ tick
   thử gửi → bị chặn; tick → CONFIRMED, timeline có mốc "Đã xác nhận" với ghi chú "Đã gọi xác nhận khách" và tên người thao
   tác; e-mail "Đã xác nhận" trong `.outbox`.
5. Giao hàng: nhập mã vận đơn `VD10TEST01` → SHIPPING, e-mail có mã vận đơn; nút Hủy vẫn có (Admin). Đã giao → DELIVERED,
   thanh toán COD chuyển "Đã thanh toán" có thời điểm; không còn nút thao tác.

## C. Giao thất bại → hoàn hàng → tồn kho về
6. Đơn COD khác (khách đăng nhập): xác nhận (không cần tick vì không phải khách lẻ), giao, "Giao thất bại" với lý do bắt
   buộc → DELIVERY_FAILED, e-mail có lý do; "Hoàn hàng" → RETURNED. Sổ kho của SKU đó có dòng +n lý do RETURNED với mã đơn
   và tên Admin.

## D. Hủy đơn đã thanh toán → cần hoàn tiền → ghi nhận hoàn tiền
7. Đơn VietQR: đặt, `POST /dev/payos/pay` → AWAITING_CONFIRMATION + PAID. Admin xác nhận, rồi Hủy (đơn CONFIRMED) với lý do
   → banner "đã thanh toán, sẽ chuyển Cần hoàn tiền"; sau hủy thanh toán là REFUND_REQUIRED; tồn kho về (ledger
   ORDER_CANCELLED).
8. /admin/refunds: đơn đó có trong "Cần hoàn tiền"; bấm "Đã hoàn tiền", để trống mã giao dịch → bị chặn; nhập `FT10REFUND01`
   → chuyển tab "Đã hoàn tiền" có mã và thời điểm; e-mail "Mirra đã hoàn tiền" trong `.outbox`; chi tiết đơn hiện refund ref.
   Gọi lại hoàn tiền cùng payment qua API → INVALID_TRANSITION.

## E. Tồn kho
9. /admin/inventory: tick "Chỉ hàng sắp hết" → danh sách chỉ các SKU tồn ≤ ngưỡng, đếm "SKU sắp hết"; bỏ tick → đủ danh sách.
10. Chọn một SKU: Điều chỉnh "Nhập hàng" +5 với ghi chú → tồn tăng 5, sổ kho có dòng RECEIVE +5 với tên Admin; "Điều chỉnh"
    −(tồn+1) → bị chặn phía trình duyệt; "Điều chỉnh" không ghi chú → bị chặn; "Điều chỉnh" −2 có ghi chú → tồn giảm 2.
11. Sổ kho: lọc theo ngày hôm nay có các dòng vừa tạo, mới nhất trước; link mã đơn mở đúng chi tiết.

## F. Biên
12. Hai tab Admin cùng mở một đơn chờ xác nhận: tab 1 xác nhận; tab 2 bấm Hủy → banner INVALID_TRANSITION và chi tiết được
    tải lại đúng trạng thái.
13. Khách lẻ có đơn bị Admin hủy: mở link e-mail hủy → S10 hiện "Đã hủy" với lý do.

## Báo cáo
Tiếng Việt: bảng Bước | Kỳ vọng | Kết quả | Ảnh (đường dẫn tuyệt đối); request core (route, status) cho các thao tác; lỗi với
mức độ và cách tái hiện; những gì chưa test được và lý do. Ảnh trong `shots/` của thư mục này.
