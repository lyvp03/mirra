# Kịch bản kiểm thử UI – C4 (UC04 hồ sơ & sổ địa chỉ, UC06 giỏ hàng, UC16 thẻ xác nhận, UC31 4a thẻ set)

Môi trường: web http://localhost:3000, core-api :8000/api/v1, ai :8001/ai/v1 (model thật). Trình duyệt Chromium headed,
slowMo 150, 1 persistent context desktop (1280x720) + 1 persistent context mobile (390x844), chạy lần lượt.
Tài khoản: tự tạo `uitest4-<time>@example.com`. Tối đa 5 tin nhắn chat cho cả bài. Không ghi DB, không sửa repo.

Sản phẩm dùng (dữ liệu dev, 193 SP, không SP nào sắp hết hàng):
- Georgie Cardigan `georgie-cardigan` (990k → 790k sale; màu Kem / Xanh navy; S M L)
- Poppy Skirt `poppy-skirt` (940k → 785k; Xanh navy / Đen)
- Lola Mules `lola-mules` (600k; Bạc / Nâu / Đen)
- Fleur Top `fleur-top` (525k; Kem S/M/L) – dùng cho chat add_to_cart
- Mimi Tee `mimi-tee` (390k) – dùng cho thẻ bị hủy
Quy tắc freeship (settings công khai): từ 499.000đ trong 30 km, từ 799.000đ mọi khoảng cách.

## F1 Giỏ hàng khách vãng lai (UC06.1, 06.2; S04, S05, S06)
| # | Bước | Kỳ vọng |
|---|---|---|
| 1.1 | Mở /products/georgie-cardigan, chọn màu Xanh navy, size M, tăng số lượng lên 2, Thêm vào giỏ | Mini-cart mở, status "Đã thêm Georgie Cardigan · Xanh navy · M", dòng 1, "Tạm tính (2 sản phẩm)" = 1.580.000đ, dòng freeship "được miễn phí giao hàng" (≥799k), nút Xem giỏ hàng; header "Giỏ hàng, 1 sản phẩm" |
| 1.2 | Thêm Poppy Skirt Đen S x1 và Lola Mules Nâu M x1 | Mini-cart 3 dòng, tạm tính 1.580.000+785.000+600.000 = 2.965.000đ |
| 1.3 | Giá trong mini-cart/giỏ = giá trang SP (giá sale + giá gốc gạch) | Khớp API `effective_price` |
| 1.4 | Mở /cart | Tiêu đề "Giỏ hàng (3)", Chọn tất cả (3/3) tick, tóm tắt đơn 2.965.000đ, không có nút Thanh toán, gợi ý guest "Đăng nhập để lưu giỏ hàng" link tới /login?next=%2Fcart, hộp "Hỏi Mirra về giỏ hàng" |
| 1.5 | Tăng số lượng Poppy Skirt lên 2, giảm về 1 | Tổng cập nhật, đếm sản phẩm cập nhật |
| 1.6 | Đổi màu/size tại chỗ: Lola Mules Nâu M → Đen M | Dòng đổi tên biến thể, vẫn 3 dòng, giá giữ nguyên |
| 1.7 | Reload trang | 3 dòng còn nguyên (localStorage mirra.cart) |
| 1.8 | Mở tab 2 /cart | 3 dòng; xóa 1 dòng ở tab 2 → tab 1 cập nhật còn 2 (storage event) |
| 1.9 | Bỏ chọn 1 dòng | Chọn tất cả (1/2), tóm tắt chỉ tính dòng chọn |
| 1.10 | Giới hạn 10/dòng: trang SP Georgie Cardigan Xanh navy M, số lượng 10, Thêm | Lỗi "Giỏ đã có 2 chiếc mẫu này… Mỗi sản phẩm tối đa 10 chiếc" (count đúng), giỏ không đổi |
| 1.11 | Giới hạn tồn kho | Không thể kiểm (không biến thể nào tồn < 10) → ghi nhận |
| 1.12 | Xóa đã chọn (chọn tất cả) | Trạng thái trống "Giỏ hàng đang trống", header "chưa có sản phẩm", nút Xem sản phẩm mới + Hỏi Mirra |
| 1.13 | Chuyển ngôn ngữ EN trên /cart (trống) và trên trang có hàng | Văn bản đổi sang EN, không lỗi |

## F2 Đăng ký với giỏ khách 3 dòng (UC06.3 gộp giỏ; UC01)
| # | Bước | Kỳ vọng |
|---|---|---|
| 2.1 | Thêm lại 3 dòng (Georgie Xanh navy M x2, Poppy Đen S x1, Lola Đen M x1) | Header 3 |
| 2.2 | /register: tên "Lý Kiểm Thử", email uitest4-<t>@example.com, mật khẩu, đồng ý điều khoản, Đăng ký | Màn "Kiểm tra hộp thư", đã đăng nhập (header tên), gộp giỏ 1 lần: header vẫn 3 sản phẩm |
| 2.3 | GET /cart bằng token | 3 dòng, số lượng 2/1/1, subtotal 2.965.000 |
| 2.4 | Reload 2 lần | Số lượng không nhân đôi (vẫn 2/1/1), localStorage mirra.cart = null |
| 2.5 | Outbox: mở file mail mới nhất, lấy link xác thực, mở | "Email đã được xác thực"; /account/profile hiện "Đã xác thực" |

## F3 Giỏ của Customer (UC06.1, 06.2)
| # | Bước | Kỳ vọng |
|---|---|---|
| 3.1 | Thêm Fleur Top Kem S x1 từ trang SP | Mini-cart 4 dòng, GET /cart có dòng |
| 3.2 | /cart: tăng Lola lên 3, đổi biến thể Poppy Đen S → Xanh navy S, xóa Fleur Top | API khớp |
| 3.3 | Đăng xuất | Header về "Đăng nhập", nút giỏ hiện "chưa có sản phẩm" (giỏ tài khoản không còn trong tab), /cart trống |
| 3.4 | Đăng nhập lại | Header 3 sản phẩm, /cart đúng 3 dòng như trước |

## F4 Hồ sơ S15 (UC04.1)
| # | Bước | Kỳ vọng |
|---|---|---|
| 4.1 | Menu tài khoản → Hồ sơ | /account/profile, "Xin chào, …", email read-only + badge xác thực |
| 4.2 | Sửa tên "Lý Kiểm Thử Hai", SĐT 0912345678, Lưu | "Đã lưu thay đổi.", header đổi tên; reload giữ |
| 4.3 | Đổi mật khẩu với mật khẩu hiện tại sai | "Mật khẩu hiện tại không đúng." tại trường, vẫn đăng nhập |
| 4.4 | Mật khẩu mới yếu ("1234567") | Lỗi tại trường mật khẩu mới (client "ít nhất 8 ký tự" hoặc WEAK_PASSWORD) |
| 4.5 | Mật khẩu hiện tại đúng, mới hợp lệ | "Đã đổi mật khẩu. Các thiết bị khác đã được đăng xuất…", vẫn đăng nhập; reload vẫn đăng nhập |
| 4.6 | Thiết bị khác (context mobile đã đăng nhập trước đó) reload | Bị đăng xuất (refresh token thu hồi) |
| 4.7 | Đăng nhập lại bằng mật khẩu mới (ở mobile) | Thành công |

## F5 Sổ địa chỉ S16 (UC04.2, 04.3)
| # | Bước | Kỳ vọng |
|---|---|---|
| 5.1 | /account/addresses | "Bạn chưa lưu địa chỉ nào.", nút Thêm địa chỉ |
| 5.2 | Thêm #1: Thành phố Hà Nội → tìm "Hoàng Mai" → chọn Phường Hoàng Mai | Thẻ hiện, badge Mặc định (địa chỉ đầu), dòng địa chỉ "…, Phường Hoàng Mai, Thành phố Hà Nội" |
| 5.3 | Thêm #2..#5 (tỉnh khác nhau), #3 tick "Đặt làm địa chỉ mặc định" | 5 thẻ, đúng 1 badge mặc định (#3), mặc định xếp đầu |
| 5.4 | Nút Thêm địa chỉ ẩn, thông báo "Sổ địa chỉ có tối đa 5 địa chỉ…" | Hiện |
| 5.5 | API: POST địa chỉ thứ 6 bằng token | 409 ADDRESS_LIMIT_REACHED |
| 5.6 | Đặt #2 làm mặc định | "Đã đổi địa chỉ mặc định.", badge chuyển |
| 5.7 | Sửa #4: đổi SĐT và phường | Lưu, hiện giá trị mới |
| 5.8 | Xóa địa chỉ mặc định | Hộp xác nhận có câu "Đây là địa chỉ mặc định…"; sau xóa còn 4, địa chỉ mới nhất còn lại thành mặc định |
| 5.9 | Kết hợp sai: SĐT "12", tên trống → lỗi client; API ward của tỉnh khác → 422 INVALID_WARD | Thông báo tại trường |

## F6 Chat Customer (UC16, UC31 4a) – tối đa 5 tin
| # | Bước | Kỳ vọng |
|---|---|---|
| 6.0 | Guest (context mobile trước đăng nhập hoặc desktop sau đăng xuất) thấy nút "Hỏi Mirra"; Customer cũng thấy | Cả hai có chat |
| 6.1 | Mở chat lần đầu khi đã đăng nhập | Lời chào/cuộc trò chuyện (GET /chat/conversations → tạo mới), không gọi guest-sessions |
| 6.2 | Tin 1: "Thêm 2 chiếc Fleur Top màu Kem size M vào giỏ giúp mình" | Thẻ "Cần bạn xác nhận": summary, đếm ngược "hết hạn sau N phút", Hủy / Xác nhận |
| 6.3 | Xác nhận | "Đã xác nhận.", trả lời tiếp, link Xem giỏ hàng; GET /cart có Fleur Top Kem M qty 2 (+1 nếu đã có); header cập nhật |
| 6.4 | Tin 2: "Thêm 1 áo Mimi Tee size S vào giỏ nhé" | Thẻ xác nhận → Hủy → "Đã hủy."; giỏ không đổi |
| 6.5 | Tin 3: "Phối đồ với chân váy Poppy Skirt giúp mình" | Thẻ "Set phối đồ 1/N": 2 món ảnh+tên+giá, Cả set tổng, lý do, nút Thêm cả set (không có Thử cả set) |
| 6.6 | Thêm cả set → chọn size → Thêm vào giỏ | "Đã thêm cả set vào giỏ.", GET /cart có 2 biến thể mới |
| 6.7 | Reload, mở chat | Lịch sử còn; thẻ đã quyết định không còn nút; thẻ set vẫn hiện (card trong message) |
| 6.8 | Staff/Admin | Bỏ qua (không có tài khoản không ghi DB) |

## F7 ?next=
| 7.1 | Guest mở /account/profile | Chuyển /login?next=%2Faccount%2Fprofile; đăng nhập → về /account/profile |
| 7.2 | /login?next=//evil.test/ đăng nhập | Về / |

## F8 Mobile 390x844 (context mobile)
| 8.1 | /cart có hàng (guest) | Tóm tắt cố định đáy, không cuộn ngang |
| 8.2 | Mini-cart | Vừa màn |
| 8.3 | Đăng nhập → /account/profile, /account/addresses + form | Không cuộn ngang |
| 8.4 | Chat với thẻ (lịch sử) | Thẻ vừa khung |

## F9 Ngôn ngữ
| 9.1 | EN trên /cart, /account/profile, /account/addresses, chat | Văn bản EN, hoạt động |
