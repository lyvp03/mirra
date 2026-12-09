# Kịch bản kiểm thử UI: Hồ sơ (S15) và Sổ địa chỉ (S16) — UC04

Nguồn: `docs/design/01-uc/UC04.md`; `docs/plans/c4-profile-addresses-cart.md` mục 2, 3, 5; ADR 0022;
`web/messages/vi.json` (khóa `account`, `profile`, `addresses`, `auth`, `login`, `errors`);
`web/e2e/account-pages.spec.ts` (selector); mockup 08.2 trang 05 (S15), 06 (S16), 08.5 (mobile).

Môi trường: web http://localhost:3000, core-api http://localhost:8000/api/v1 (34 tỉnh, 3.321 phường/xã).
Trình duyệt Chromium headed 1366x768, một persistent context; mỗi bước chụp ảnh `shots/NN-*.png`.
Tài khoản duy nhất: `uitest5-<epoch>@example.com`, mật khẩu `Mirra-uitest5!`.
Giới hạn 20 request/phút/IP trên các endpoint đăng nhập, dùng chung với 2 agent khác → mỗi lần đăng nhập cách nhau ≥ 5 giây, nếu 429 thì chờ 60 giây rồi thử lại, không ghi là lỗi.

## Luồng A — Đăng ký và xác thực
| # | Bước | Kết quả mong đợi | Nguồn |
|---|------|------------------|-------|
| A1 | Mở `/register`, điền Họ tên "Lê Thị Uyên", email, SĐT 0901234567, mật khẩu, nhập lại, tick điều khoản, Đăng ký | Màn "Kiểm tra hộp thư của bạn" với email; người dùng đã được đăng nhập (header hiện tên) | vi `checkInbox`, register-form |
| A2 | Lấy link `verify-email?token=` trong file mới nhất của `core_api/.outbox/` có tên chứa email, mở trong trình duyệt | "Email đã được xác thực" | vi `verifyEmail` |
| A3 | Mở `/account/profile` | Nhãn email "Đã xác thực" (xanh) | S15, vi `profile.verified` |

## Luồng B — `?next=` khi đăng nhập
| # | Bước | Kết quả mong đợi | Nguồn |
|---|------|------------------|-------|
| B1 | Đăng xuất; là khách mở `/account/profile` | Chuyển tới `/login?next=%2Faccount%2Fprofile` | account-frame, `loginHref` |
| B2 | Đăng nhập tại đó | Về lại `/account/profile`, tiêu đề "Hồ sơ" | e2e test 1 |
| B3 | Đăng xuất; mở `/login?next=//evil.test/`, đăng nhập | Về `/` (trang chủ), không rời site | `safeNext`, e2e test 2 |

## Luồng C — Hồ sơ S15 (UC04.1)
| # | Bước | Kết quả mong đợi | Nguồn |
|---|------|------------------|-------|
| C1 | Sửa Họ tên → "Lê Thị Uyên Nhi", SĐT → "0987654321", Lưu thay đổi | Banner "Đã lưu thay đổi."; header hiện tên mới; lời chào "Xin chào, Thị Uyên Nhi" | vi `profile.saved`, `account.hello` |
| C2 | Tải lại trang | Tên và SĐT mới vẫn còn trong form và header | PATCH /me bền vững |
| C3 | SĐT "12ab" → Lưu | Lỗi tại trường: "Số điện thoại gồm 9 đến 14 chữ số…", không gọi PATCH | `profileSchema`, vi `auth.validation.phoneInvalid` |
| C4 | Đổi mật khẩu với mật khẩu hiện tại sai, mới hợp lệ | Lỗi tại trường "Mật khẩu hiện tại không đúng."; vẫn đăng nhập; số request `/auth/refresh` không tăng (không refresh storm) | plan §5 "retry on UNAUTHENTICATED only"; vi `profile.wrongPassword` |
| C5 | Mật khẩu mới yếu "1234567" (7 ký tự) | Lỗi tại trường "Mật khẩu cần ít nhất 8 ký tự." (client); thử thêm "12345678" → core trả WEAK_PASSWORD "Mật khẩu chưa đủ mạnh…" nếu core có quy tắc mạnh hơn độ dài | `passwordChangeSchema`, vi `errors.WEAK_PASSWORD` |
| C6 | Mở tab 2 đã đăng nhập (`/account/addresses`); ở tab 1 đổi mật khẩu đúng → `Mirra-uitest5-2!` | Tab 1: banner "Đã đổi mật khẩu. Các thiết bị khác đã được đăng xuất, thiết bị này vẫn đăng nhập." và vẫn ở `/account/profile`. Tab 2: khi tải lại / refresh token bị thu hồi → trạng thái khách (về trang chủ hoặc `/login`) | UC04.1 "thu hồi các phiên khác"; plan §3.3 (access token tab 2 còn sống tối đa 15 phút → kiểm tra bằng reload) |
| C7 | Đăng nhập lại bằng mật khẩu cũ (ở tab mới sau khi đăng xuất) | Bị từ chối "Email hoặc mật khẩu không đúng…" ; mật khẩu mới thì vào được | UC04.1 |

Lưu ý: tab 2 trong cùng persistent context dùng chung cookie refresh → khi tab 1 đổi mật khẩu, cookie mới được set cho cả hai tab; vì vậy "thiết bị khác" được mô phỏng bằng context thứ hai (profile riêng) đăng nhập trước, rồi tải lại sau khi đổi mật khẩu.

## Luồng D — Sổ địa chỉ S16 (UC04.2, UC04.3)
Dữ liệu: Thành phố Hà Nội (mã 01): Phường Hoàng Mai (00331), Phường Hoàng Liệt (00337), Phường Bạch Mai (00292), Phường Tương Mai (00322); Thành phố Hồ Chí Minh (79): Phường Bến Thành (26743).
| # | Bước | Kết quả mong đợi | Nguồn |
|---|------|------------------|-------|
| D0 | Mở `/account/addresses` | "Bạn chưa lưu địa chỉ nào.", nút "Thêm địa chỉ" | vi `addresses.empty` |
| D1 | Thêm địa chỉ 1: chọn tỉnh "Thành phố Hà Nội", tìm "hoang mai", chọn "Phường Hoàng Mai", đường "Số 1 Giải Phóng"; ô mặc định bị khóa với ghi chú "Địa chỉ đầu tiên là địa chỉ mặc định." | Thẻ "Lê Thị Uyên Nhi" có nhãn "Mặc định", dòng "Số 1 Giải Phóng, Phường Hoàng Mai, Thành phố Hà Nội" | plan §3.1 |
| D2 | Thêm địa chỉ 2 (Hoàng Liệt), 3 (Bạch Mai), 4 (Tương Mai), 5 (TP HCM, tìm "ben thanh") | 5 thẻ; mặc định vẫn là địa chỉ 1 và đứng đầu; sau địa chỉ 5 nút "Thêm địa chỉ" biến mất, hiện "Sổ địa chỉ có tối đa 5 địa chỉ. Xóa bớt…" | vi `addresses.limit` |
| D3 | Gọi thẳng `POST /me/addresses` lần 6 bằng bearer token | 409 `ADDRESS_LIMIT_REACHED` | plan §2 |
| D4 | "Đặt làm mặc định" trên địa chỉ TP HCM | Banner "Đã đổi địa chỉ mặc định."; nhãn Mặc định chuyển; thẻ đó lên đầu | UC04.3 |
| D5 | Sửa địa chỉ 2: tên "Nguyễn Văn Giao", đường "Ngõ 5 Linh Đàm", phường → Phường Tương Mai | Thẻ cập nhật cả 3 trường; PATCH chỉ gửi trường đổi + province/ward đi cùng | `changesOf` |
| D6 | Sửa địa chỉ: chọn tỉnh TP HCM nhưng gửi ward_code của Hà Nội (qua PATCH/POST thủ công bằng token, vì UI reset phường khi đổi tỉnh) | 422 `INVALID_WARD`; UI với cùng lỗi hiển thị "Phường/xã không thuộc tỉnh/thành phố đã chọn." (kiểm tra bằng route interception nếu được) | plan §2 |
| D7 | Bấm "Thêm địa chỉ" (sau khi xóa 1) rồi Lưu địa chỉ với form trống | 5 lỗi bắt buộc: họ tên, SĐT, tỉnh, phường, địa chỉ cụ thể; không gọi POST | vi `addresses.validation.*Required` |
| D8 | Xóa địa chỉ mặc định (TP HCM): hộp thoại "Xóa địa chỉ này?" có câu "Đây là địa chỉ mặc định: địa chỉ mới nhất còn lại sẽ thành mặc định." → Xóa | "Đã xóa địa chỉ."; còn 4 thẻ; địa chỉ mới nhất còn lại (Tương Mai, địa chỉ 4) thành mặc định | plan §3.1 |
| D9 | `GET /me/addresses` bằng bearer token | Khớp màn hình: 4 thẻ, mặc định đứng đầu, rồi mới → cũ; tên/phường đã sửa | plan §2 |
| D10 | Hủy form đang mở | Form đóng, focus trở về nút Thêm | address-book `close` |

## Luồng E — Staff/Admin
Chỉ khi có sẵn tài khoản staff/admin mà không ghi DB. Không có tài khoản nào như vậy được cấp → bỏ qua, ghi rõ.

## Luồng F — Mobile 390x844 và ngôn ngữ
| # | Bước | Kết quả mong đợi |
|---|------|------------------|
| F1 | 390x844 `/account/profile` | Không cuộn ngang (`scrollWidth <= clientWidth`), menu tài khoản cuộn ngang trong nav, form 1 cột |
| F2 | 390x844 `/account/addresses`, mở form Thêm | Form 1 cột, không cuộn ngang; select tỉnh/phường full width |
| F3 | Bấm "EN" trong header ở cả 2 màn | Tiêu đề "Profile"/"Address book", nhãn "Receiver's full name"; bấm "VI" quay lại tiếng Việt |
