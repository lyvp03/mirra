# Webcam: thử cả bộ (áo + quần/váy) cùng lúc (2026-12-25)

ADR 0040 (ghi chú ngày 2026-12-25). Server: `tryon_gpu`, backend `wearact`, H100, bộ giải mã TAE, seed 42, đúng cấu
hình đang chạy cho shop.

## Lỗi

Thử một món thì đúng. Thử cả bộ (Bella Top trễ vai + Sunny Shorts) thì quần lên trước, áo lên sau hoặc không lên, và
tay áo đang mặc vẫn còn. Chạy lại trên H100 với video có sẵn thì gặp đúng lỗi này.

## Nguyên nhân

- WearAct nhận một ảnh ghép (áo trên, quần dưới) và câu lệnh chung chung "Replace the person's top and trousers or
  skirt with the garments in [image1]". Trong 291 nhiệm vụ mẫu của WearAct không có nhiệm vụ nào đưa hai món rời, nên
  model thường chỉ mặc một món.
- Khối hình đầu tiên (5 khung) được giữ làm mốc cho cả phiên. Khối đầu sai món nào thì món đó sai gần như đến hết phiên.

## Cách kiểm tra

121 lượt chạy ngắn (1 đến 7 giây hình) với 6 bộ đồ của shop và 4 đoạn video: người đứng, người xoay một vòng, người
mặc áo nỉ rộng ở nhà, người ở gần camera rồi lùi ra. Mỗi lượt được chấm bằng mắt; đoạn người đứng còn được đo màu: bao
nhiêu phần áo đỏ và quần đen cũ còn thấy trong khung xấu nhất.

## Kết quả

| Cách | Đủ hai món, không sót đồ cũ | Tốc độ, khung đầu | Ghi chú |
|---|---|---|---|
| Đang chạy | 4/10 | 42,5 fps, 0,61 s | 3 bộ còn nguyên 99 đến 100% áo hoặc quần cũ |
| **Gọi tên hai món trong câu lệnh** | **10/10** | **42,4 fps, 0,63 s** | Cùng ảnh ghép, không tốn thêm GPU |
| Hai ảnh riêng, có gọi tên | 6/6 (một video) | 0,66 s | Đúng chi tiết nhất, nhưng phải đổi giao diện nhà cung cấp (B6 4-3) |
| Khối đầu mặc hai lượt (áo rồi quần) | 12/12 | khung đầu 1,11 s | Phải sửa cách chạy model; đôi khi thừa một bàn tay |
| Mọi khối mặc hai lượt | 10/11 | khoảng một nửa | Ở gần camera thì vải quần bị vẽ lên áo |
| Hai món cạnh nhau, câu lệnh cũ | sai với quần dài | như cũ | Quần cũ còn nguyên |

10 ô của hai dòng đầu là cùng một tập: 6 bộ với người đứng, 3 bộ với người mặc áo nỉ, 1 bộ với người ở gần camera.
Bộ của lỗi này còn được chạy 6 giây với người xoay một vòng: cách mới giữ đủ hai món suốt đoạn, cách đang chạy thì
không.

Ảnh: `mirra-export/evidence/webcam-set-2026-12-25/` (ngoài repo), bắt đầu từ `1_truoc_sau.jpg`.

## Cách sửa

Câu lệnh gọi tên từng món và phần cơ thể áo để hở, ví dụ: "Replace the person's top with the off-the-shoulder top,
leaving the shoulders and arms bare, and replace the person's bottoms with the shorts shown in [image1], …".

Loại đồ được đọc từ tên tiếng Việt và câu đầu của mô tả, là nội dung ai-service đã lưu cho tìm kiếm. Cả 107 áo và
quần/váy của shop đều ra đúng loại, đã so với ảnh từng món. Món nào không đọc ra loại thì vẫn mở phiên với câu lệnh cũ và
ghi một cảnh báo.

## Chạy thật qua shop (cùng ngày, sau khi đưa lên Modal lúc 19:56)

6 phiên đi đúng đường của trang shop: đăng nhập, `POST /webcam/sessions`, gửi 2 giây video qua WebSocket. Ngoài bộ của
lỗi này, các bộ còn lại được chọn để thử những từ chưa đo ở trên.

| Bộ | Áo, quần/váy trong câu lệnh | Kết quả |
|---|---|---|
| Bella Top + Sunny Shorts | trễ vai, quần short | Đủ hai món từ khung đầu |
| Luna Top + Millie Skirt | hở vai, váy mini | Đủ hai món; dây áo to bản hơn ảnh |
| Clementine Top + Joan Skirt | hở vai, váy midi | Đủ hai món |
| Mimi Tee + Stella Skirt | tay ngắn, váy maxi | Đủ hai món |
| Penny Top + Penny Skirt | sát nách, váy mini | Đủ hai món, váy không còn bị dài; quanh cổ có một vệt như vòng cổ |
| Rosie Top + Aurelia Pants | hở vai, quần dài | Đủ hai món |

Khởi động nguội 29,6 giây (lần đo trước 28,3), mở phiên khi máy nóng 1,0 đến 1,4 giây, khung đầu 1,6 đến 1,9 giây sau
khi nối, 21 đến 36 khung/giây. Ảnh: `7_chay_that_qua_shop.jpg` cùng thư mục.

## Chưa đo

Một phiên đủ 20 giây trước webcam thật, trên trang shop. Đoạn dài nhất đã chấm với câu lệnh mới là 7 giây.

## Chi phí

0,90 USD tiền GPU cho ba đợt thử và khoảng 0,27 USD để mã hóa câu lệnh rồi chạy thật, trừ vào credit miễn phí của
Modal; hóa đơn tháng 12 vẫn là 0,00 USD.
