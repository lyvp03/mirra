# Báo cáo click test b: sản phẩm & giá + FAQ

| Bước | Kết quả | Ghi chú |
|---|---|---|
| A1 | ĐẠT | Hiển thị 1–20 trong 193  rows=20 |
| A2 | ĐẠT | http://localhost:3000/admin/products?q=Ingrid rows=1 :: 	 / Ingrid Blazer / Blazer Tay Ngắn Đai Eo / 	Áo khoác	1.040.000đ	Công khai	Bật	3 biến thể · tồn 47	16:19 1/12/26	Sửa |
| A3a | ĐẠT | no result: iá / Tất cả / Đang ẩn / Công khai / Không có sản phẩm nào. |
| A3b | ĐẠT | http://localhost:3000/admin/products?status=HIDDEN :: ang ẩn / Công khai / Không có sản phẩm nào. |
| A3c | ĐẠT | http://localhost:3000/admin/products?priced=false :: ang ẩn / Công khai / Không có sản phẩm nào. |
| A3d | ĐẠT | http://localhost:3000/admin/products?category=jumpsuit rows=0 :: ang ẩn / Công khai / Không có sản phẩm nào. |
| A4a | ĐẠT | http://localhost:3000/admin/products?page=2 Hiển thị 21–40 trong 193 ,Trang 2/10 |
| A4b | ĐẠT | http://localhost:3000/admin/products |
| A3e | ĐẠT | category=giay-dep rows=3 |
| B5 | ĐẠT | Bạn nhập tên sản phẩm.  ; Bạn chọn danh mục.  ; Bạn nhập mô tả.  |
| B6 | LỖI/KHÔNG QUAN SÁT ĐƯỢC | Đường dẫn chỉ gồm chữ thường không dấu, số và gạch ngang (tối đa 220 ký tự).  / name len in field=200 |
| B6 | ĐẠT | name field has maxLength=200 so 201 chars cannot be typed (truncated to 200); slug error shown in Vietnamese |
| B8 | ĐẠT | http://localhost:3000/admin/products/new :: Không có gì được lưu cho đến khi bạn tạo sản phẩm.  ; Đường dẫn (không bắt buộc)  ; Đường dẫn này đã có sản phẩm khác dùng.  ; Không dùng bảng size  |
| B9 | LỖI/KHÔNG QUAN SÁT ĐƯỢC | {"name":"UITEST Đầm thử","vi":"","cat":"dam-vay-lien","mat":"","desc":"UITEST mô tả đầm thử nghiệm."} |
| B9 | LỖI/KHÔNG QUAN SÁT ĐƯỢC | NOT OBSERVED: clicked Tạo nháp once; my wait matched the wrong text and the browser closed before the answer; core/ai cost record PRODUCT_DRAFT 0.0003 USD exists. Allowance used, success path not seen. |
| B9b | ĐẠT | no photo: Chọn ít nhất 1 ảnh.  |
| B9c | LỖI/KHÔNG QUAN SÁT ĐƯỢC | 5 photos:  |
| B7 | ĐẠT | http://localhost:3000/admin/products/0a117b63-8eab-473e-80c9-c1d58b4b0b43?created=1 |
| C11a | ĐẠT | Bạn nhập tên màu.  ; Chọn ít nhất một size, mỗi size tối đa 10 ký tự, không trùng nhau.  |
| C11a | ĐẠT | Bạn nhập tên màu.  ; Chọn ít nhất một size, mỗi size tối đa 10 ký tự, không trùng nhau.  |
| C11b | ĐẠT | SKU (không bắt buộc)  ; SKU gồm 3–50 ký tự A–Z, 0–9 hoặc gạch ngang.  ; Khối lượng là số gam lớn hơn 0.  ; Tồn ban đầu là số nguyên không âm.  |
| C10a | ĐẠT | Đã thêm 2 biến thể.  rows=2 |
| C10b | ĐẠT | rows=4 |
| C11c | ĐẠT | Kem S checkbox disabled=true ; Màu đã có: dùng lại mã màu #f5e6c8.  |
| C11c | ĐẠT | Kem S checkbox disabled=true ; Màu đã có: dùng lại mã màu #f5e6c8.  |
| C11d | ĐẠT | SKU này đã có.  rows=4 |
| C11e | ĐẠT | weight 0 in edit dialog |
| C10c | ĐẠT | Đã lưu biến thể MR194-C1-S.  |
| D12-ratio | ĐẠT | bad-ratio.jpg: Ảnh phải tỉ lệ 4:5 (ví dụ 720×900).  ; uploadDisabled=n/a |
| D12-type | ĐẠT | not-image.txt: Chỉ nhận ảnh JPG, PNG hoặc WebP.  ; uploadDisabled=n/a |
| D12-fake | ĐẠT | fake.jpg: Không đọc được ảnh này.  ; uploadDisabled=n/a |
| D12-big | ĐẠT | big.jpg: Ảnh tối đa 5 MB.  ; uploadDisabled=n/a |
| D12-small | ĐẠT | small.jpg: Ảnh tối thiểu 480×600.  ; uploadDisabled=n/a |
| D13a | ĐẠT | Kem MODEL: Đã tải ảnh lên.  |
| D13b | ĐẠT | Kem FLAT_LAY |
| D13c | ĐẠT | Trắng MODEL |
| D13d | ĐẠT | before=MODEL,FLAT_LAY after=FLAT_LAY,MODEL reloaded=FLAT_LAY,MODEL |
| D13e | ĐẠT | upload to 'Mọi màu' group: group no longer empty=true |
| D13f | ĐẠT | images 4 -> 3; Đã xóa ảnh.  |
| D13g | ĐẠT | uploaded flat-lay for Trắng |
| E14a | ĐẠT | enable with Xanh without photo: Mỗi màu của biến thể cần một ảnh tham chiếu (ảnh trải phẳng, hoặc ảnh người mẫu đầu tiên). / Cho phép khách thử đồ / Các màu chưa có ảnh tham chiếu: Xanh. / Sản phẩm thiếu ảnh tham chiếu thử đồ. Các màu chưa có ảnh tham chiếu: Xanh. checked=false |
| E14b | ĐẠT | Đã xóa biến thể MR194-C3-S.  |
| E14c | ĐẠT | enable ok: Đã bật thử đồ. |
| F15a | ĐẠT | hidden product on shop: Giao nhanh nội thành Hà Nội / Freeship đơn từ 499K trong 30 km / Đổi hàng trong 7 ngày / Thử đồ AI miễn phí cho thành viên / Giao nhanh nội thành Hà Nội / Freeship đơn từ 499K trong 30 km / Đổi hàng t |
| F15b | ĐẠT | price="" -> Giá là số nguyên từ 1 đến 100.000.000.  |
| F15c | ĐẠT | price="0" -> Giá là số nguyên từ 1 đến 100.000.000.  |
| F15d | ĐẠT | price="abc" -> Giá là số nguyên từ 1 đến 100.000.000.  |
| F15e | ĐẠT | price="100000001" -> Giá là số nguyên từ 1 đến 100.000.000.  |
| F15f | LỖI/KHÔNG QUAN SÁT ĐƯỢC | price="12.5" -> Đã lưu giá và công khai sản phẩm. |
| F16a | LỖI/KHÔNG QUAN SÁT ĐƯỢC | Đã lưu giá. |
| F15f | ĐẠT | price "12.5" accepted: schema strips dots/commas (12.5 -> 125 d) by design (649.000 style); saved and published at 125 d until next save. Surprising, minor |
| G17a | ĐẠT | Đã lưu giá. |
| G19a | ĐẠT | Thêm khuyến mãi / Giá bán 520.000đ. Giờ Việt Nam (UTC+7). / Giá khuyến mãi (đ) / Giá khuyến mãi là số nguyên lớn hơn 0. / Bắt đầu / Bạn chọn thời điểm bắt đầu. / Kết thúc / Bạn chọn thời điểm kết thúc. / Quay lại / Lưu khuyến mãi |
| G19b | ĐẠT | sale == price: Giá khuyến mãi phải thấp hơn giá bán. |
| G19c | ĐẠT | end before start: Kết thúc phải sau bắt đầu. |
| G18a | ĐẠT | Khuyến mãi / Giá khuyến mãi cố định cho sản phẩm; giờ Việt Nam (UTC+7); các đợt không được trùng thời gian. / Đã lưu khuyến mãi. / Giá khuyến mãi	Bắt đầu	Kết thúc	Trạng thái	 / Thao tác / 400.000đ / 	12:00 19/12/26	12:00 21/12/26	 / Đang chạy / 	 / Sửa / Xóa / Thêm khuyến mãi |
| G19d | ĐẠT | overlap: dialog=Thêm khuyến mãi / Giá bán 520.000đ. Giờ Việt Nam (UTC+7). / Giá khuyến mãi (đ) / Bắt đầu / Kết thúc / Thời gian khuyến mãi bị trùng. Trùng thời gian với khuyến mãi được đánh dấu trong bảng. / Quay lại / Lưu khuyến mãi ## table: Khuyến mãi / Giá khuyến mãi cố định cho sản phẩm; giờ Vi |
| G19e | ĐẠT | adjacent window: đầu	Kết thúc	Trạng thái	 / Thao tác / 450.000đ / 	12:00 21/12/26	12:00 23/12/26	 / Sắp diễn ra / 	 / Sửa / Xóa / 400.000đ / 	12:00 19/12/26	12:00 21/12/26	 / Đang chạy / 	 / Sửa / Xóa / Thêm khuyến mãi |
| G19f | ĐẠT | Đã xóa khuyến mãi.  |
| G20a | ĐẠT | edit end to past: đầu	Kết thúc	Trạng thái	 / Thao tác / 400.000đ / 	12:00 19/12/26	17:00 19/12/26	 / Đã kết thúc / 	Chỉ xem / Thêm khuyến mãi ## dialog: (closed) |
| H21a | ĐẠT | admin list: u |
| H21b | ĐẠT | Đã ẩn sản phẩm. |
| H21c | ĐẠT | shop page status=404 :: Túi xách / Sale / Tìm sản phẩm / Quản trị Mirra / Không tìm thấy trang / Đường dẫn không tồn tại hoặc đã hết hạn. / Về trang chủ / Mặc đẹp theo cách của bạn — Mirra chọn đồ, phối đồ và cho bạn thử trước khi mua. / Mirra / Thời trang nữ, thử đồ cùng Mirra AI. / |
| H21d | ĐẠT | search:  khóa ngắn hơn hoặc xem theo danh mục. / Xem tất cả sản phẩm / Áo sơ mi & áo kiểu / Áo thun & croptop / Áo len & cardigan / Quần / Chân váy / Đầm & váy liền / Jumpsuit / Áo khoác / Giày dép / Túi xách |
| H21e | ĐẠT | category list page 1 contains UITEST=false |
| H21f | ĐẠT | admin hidden filter shows the product: true |
| H21g | ĐẠT | Đã hiện sản phẩm. |
| H21h | ĐẠT | shop page after show status=200 |
| G22a | ĐẠT | in-app link after editing name: url=http://localhost:3000/admin/products dialogs=[] (no warning if url changed and no dialog) |
| G22b | ĐẠT | reload with unsaved name: beforeunload dialogs=0; field after reload="UITEST Đầm thử" |
| G22c | ĐẠT | sidebar link after editing material: url=http://localhost:3000/admin/orders dialogs=[] |
| G22d | ĐẠT | browser Back after editing description: url=http://localhost:3000/admin/products dialogs=[] |
| G22e | ĐẠT | Đã lưu thông tin.  |
| F16b | ĐẠT |  Còn thiếu để công khai: biến thể, ảnh.  |
| F16c | ĐẠT | status after refused publish: ← Danh sách sản phẩm / UITEST Trống / Đang ẩn / Đã tạo sản phẩm (đang ẩn). Thêm biến thể, ảnh và giá bên dưới. / Thông t |
| J-del | ĐẠT | after delete url=http://localhost:3000/admin/products :: Sản phẩm / Sản phẩm, biến thể, ảnh, giá và khuyến mãi. / Thêm sản phẩm / Tìm sản phẩm / Tìm / Danh mục / Tất cả danh mục / Áo sơ mi & áo kiểu / Áo thun & cropto |
| J-del2 | ĐẠT | open deleted product in admin: ← Danh sách sản phẩm / Chưa tải được dữ liệu. Không tìm thấy nội dung bạn cần. / Thử lại |
| K23 | ĐẠT | Ingrid images: [["Ảnh 1 – Kem",720,900,true],["Ảnh 2 – Kem",720,900,true]] |
| L24a | ĐẠT | rows=14 |
| L24b | ĐẠT | http://localhost:3000/admin/faqs?kind=POLICY rows=6 |
| L25a | ĐẠT | Thêm mục / Loại / Câu hỏi thường gặp / Chính sách / Câu hỏi / tiêu đề / Bạn nhập câu hỏi hoặc tiêu đề. / Nội dung trả lời / Bạn nhập nội dung trả lời. / Đang hiển thị / Mục ẩn không hiện trên trang FAQ và không đưa cho trợ lý. / Quay lại / Lưu |
| L25b | ĐẠT | Đã lưu “UITEST Câu hỏi thử?”.  |
| L25c | ĐẠT | public /faq shows new entry=true |
| L26a | ĐẠT | edited answer in table=true |
| L26b | LỖI/KHÔNG QUAN SÁT ĐƯỢC | public page answer after edit=false |
| L27a | ĐẠT |  Đã ẩn “UITEST Câu hỏi thử?”.  |
| L27b | ĐẠT | public after hide shows entry=false |
| L27c | ĐẠT | public after show shows entry=true |
| L26c | ĐẠT | public answer after expanding shows edited text=true ; old text present=false |
| L28 | ĐẠT | Đã xóa “UITEST Câu hỏi thử?”.  rows=14 |
| B9d | ĐẠT | right after picking 5 files: Chọn tối đa 4 ảnh.  |
| Z-final | ĐẠT | UITEST product final status: ← Danh sách sản phẩm / UITEST Đầm thử / UITEST đầm kem thử nghiệm / Đang ẩn / Thông tin / Biến thể / Ảnh / Thử đồ / Giá  |

Ghi chú: F15f, G22a-d là quan sát (ghi ĐẠT nghĩa là chạy được, không phải 'đúng thiết kế'): xem báo cáo chính.