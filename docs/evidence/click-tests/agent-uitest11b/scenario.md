# Kịch bản click test b: sản phẩm & giá (UC17, UC18, UC22) + FAQ (UC21)

Nguồn: docs/plans/c8-products-prices.md (§2, §4, §5), B1 UC17/UC21/UC22. Tài khoản: Admin. Dữ liệu thử đặt tên "UITEST ...".

## A. Danh sách /admin/products
1. Mở /admin/products → bảng 20 dòng, ảnh 4:5, giá + giá gốc gạch ngang, trạng thái, thử đồ, biến thể · tồn; "Hiển thị 1–20 trong N", phân trang.
2. Tìm "Ingrid" → chỉ còn sản phẩm khớp; URL có `q=`.
3. Lọc danh mục, lọc "Đang ẩn" / "Công khai", "Chỉ sản phẩm chưa có giá" → danh sách đổi, URL giữ bộ lọc; tìm không có kết quả → trạng thái rỗng.
4. Sang trang 2, rồi "Trang trước" → số trang đổi.

## B. Tạo sản phẩm (UC17.1) /admin/products/new
5. Bấm "Tạo sản phẩm" khi để trống → lỗi tiếng Việt cho tên, danh mục, mô tả; không gọi API.
6. Nhập giá trị sai: slug "Sai Slug!" → lỗi đường dẫn; tên 201 ký tự → lỗi.
7. Nhập tên "UITEST Đầm thử", tên Việt, danh mục Đầm & váy liền, chất liệu, mô tả → "Tạo sản phẩm" → chuyển sang /admin/products/[id], báo "Đã tạo sản phẩm (đang ẩn)", trạng thái ẩn, chưa có giá.
8. Tạo trùng slug đã có → lỗi "Đường dẫn này đã có sản phẩm khác dùng" (SLUG_TAKEN).
9. (UC18) "Tạo nháp từ ảnh": dùng đúng 1 lần, 1 ảnh sản phẩm + ghi chú → biểu mẫu được điền, nhãn "Do AI tạo, hãy kiểm tra".

## C. Biến thể và ảnh (UC17.3)
10. Biến thể: thêm màu "Kem" size S,M; thêm màu "Trắng" size S,M → 4 dòng, SKU tự sinh MR###-C#-SIZE, tồn ban đầu ghi vào sổ kho.
11. Thêm trùng màu × size → bị bỏ qua / lỗi; SKU sai định dạng, khối lượng 0, hex sai, tồn âm → lỗi tiếng Việt.
12. Ảnh: tải ảnh 4:5 (600×750) cho Kem (người mẫu) + trải phẳng; cho Trắng; ảnh 1:1 → từ chối; file .txt → từ chối; JPG giả → từ chối; >5 MB → từ chối; 300×375 → từ chối.
13. Đổi thứ tự ảnh (Lên/Xuống) → thứ tự đổi và giữ sau tải lại; xóa 1 ảnh → biến mất.
14. Thử đồ: bật khi mọi màu có ảnh tham chiếu → thành công; màu thiếu ảnh → báo lỗi nêu màu.

## D. Giá, công khai (UC22.1)
15. Công khai khi chưa có giá → bị từ chối, báo thiếu giá. Giá 0 / chữ / > 100 triệu → lỗi.
16. Đặt giá 500.000 + "Công khai" → "Đã lưu giá và công khai". Cửa hàng /products có sản phẩm, tìm kiếm thấy, trang /products/[slug] mở được, giá 500.000đ.
17. Đổi giá 520.000 → cửa hàng thấy 520.000đ.

## E. Khuyến mãi (UC22.2)
18. Thêm KM giá 400.000, bắt đầu 1 giờ trước, kết thúc 2 ngày sau → trạng thái "Đang chạy"; cửa hàng hiện giá mới + giá cũ gạch.
19. KM giá ≥ giá bán → lỗi; kết thúc ≤ bắt đầu → lỗi; KM trùng thời gian → "Trùng thời gian" và đánh dấu dòng trùng.
20. Kết thúc KM (xóa/sửa) → cửa hàng về giá gốc.

## F. Ẩn / hiện
21. "Ẩn sản phẩm" → khỏi danh sách cửa hàng; /products/[slug] trả không tìm thấy; "Hiện sản phẩm" → xuất hiện lại; kết thúc: ẩn.

## G. Rời form chưa lưu
22. Sửa tên rồi bấm liên kết "← Danh sách sản phẩm" / tải lại → ghi nhận hành vi (có cảnh báo hay mất dữ liệu).

## H. Sản phẩm có sẵn (chỉ đọc)
23. Mở Ingrid Blazer (có ảnh FLAT_LAY) → mục Ảnh hiện ảnh trải phẳng hợp lý, có đánh dấu ảnh tham chiếu.

## I. FAQ /admin/faqs (UC21)
24. Mở /admin/faqs → tab FAQ / Chính sách, danh sách.
25. Thêm "UITEST Câu hỏi" trống → lỗi; điền → xuất hiện trong bảng.
26. Sửa câu trả lời → lưu, bảng cập nhật. (Không có sắp xếp lại trong giao diện: ghi nhận.)
27. Tắt "hiện" → trang FAQ công khai không còn mục; bật lại → có.
28. Xóa mục UITEST → biến mất.
