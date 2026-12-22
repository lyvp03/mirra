# Các lệnh cần dùng

Mở terminal tại thư mục `mirra` rồi chạy. Lệnh bắt đầu bằng `bash` thì chạy trong **Git Bash**.

## Dùng nhanh

| Muốn làm gì | Lệnh |
| --- | --- |
| Mở toàn bộ web | `python scripts/dev_up.py` |
| Bật GPU webcam 10 phút | `python scripts/webcam_gpu.py on --minutes 10` |
| Tắt GPU ngay | `python scripts/webcam_gpu.py off` |
| Xem GPU có đang bật không | `python scripts/webcam_gpu.py status` |
| Sao lưu dữ liệu | `bash scripts/dev_data.sh save ../mirra-export/sao-luu-du-lieu/TEN-THU-MUC` |

## 1. Mở web

1. Mở Docker Desktop, đợi nó chạy xong.
2. Chạy:

   ```
   python scripts/dev_up.py
   ```

3. Khi hiện `Open http://localhost:3000` thì vào web được. Trang quản trị: `http://localhost:3000/admin`.
4. Giữ nguyên cửa sổ terminal. Muốn tắt web thì nhấn **Ctrl+C** ở đó. Dữ liệu vẫn còn.

Nếu báo `Already in use: ports ...` thì web đang chạy ở một cửa sổ khác. Có dịch vụ nào lỗi thì xem log
trong thư mục `.dev-run`.

## 2. Webcam thử đồ bằng GPU Modal

**GPU tốn tiền từ lúc bật tới lúc tắt**, kể cả khi không ai thử.

```
python scripts/webcam_gpu.py on --minutes 10
```

| Lệnh in ra | Nghĩa là |
| --- | --- |
| `Starting the GPU...` | Đang nạp mô hình, thường mất 1–3 phút |
| `READY after 75 s` | Nạp xong hẳn, vào thử được |
| `14:05:20 READY, 8 min left, about 0.25 USD so far` | GPU vừa trả lời là vẫn sẵn sàng (hỏi lại khoảng 20 giây một lần) |
| `NOT ANSWERING` nhiều dòng liền | Mất mạng hoặc GPU có vấn đề |
| `GPU off` | Đã tắt, hết tốn tiền |
| `STOP NOT CONFIRMED` | Chưa chắc đã tắt: vào <https://modal.com/apps> kiểm tra ngay |

- Thử xong sớm thì nhấn **Ctrl+C**, rồi **đợi hiện `GPU off`** mới đóng cửa sổ.
- Lỡ đóng cửa sổ hoặc mất mạng thì chạy `python scripts/webcam_gpu.py off` cho chắc. Nếu không có ai mở
  webcam, GPU cũng tự tắt sau khoảng 1–2 phút.
- Không chạy lệnh `on` lần nữa khi GPU đang bật, vì GPU có thể phải nạp lại từ đầu.

| Giữ GPU | Khoảng |
| --- | --- |
| 5 phút | 0,5 USD |
| 10 phút | 0,9 USD |
| 30 phút | 2,3 USD |
| 45 phút | 3,4 USD |
| 90 phút (nhiều nhất) | 6,6 USD |

### Dùng iKawn thay cho Modal

Khởi động web bằng lệnh này. iKawn chờ khoảng 15–20 giây, trừ credit theo từng phiên và không cần bật GPU.

```
python scripts/dev_up.py --webcam ikawn
```

### Thử đồ bằng ảnh (OpenAI)

Ảnh thử đồ do OpenAI tạo, dùng chung key OpenAI của chatbot, khoảng 0,03 USD và 15 giây một ảnh. Không có video. Thêm ba dòng này vào cuối `ai_service/.env` rồi khởi động lại web:

```
TRYON_PROVIDER=openai
OPENAI_TRYON_MODEL=gpt-image-2.5-sunburst
OPENAI_TRYON_QUALITY=medium
```

Sau đó vào trang quản trị → Cài đặt → **Phiên bản điều khoản thử đồ**, chọn `2026-12-openai` (bản điều khoản ghi đúng là ảnh gửi tới OpenAI). Bỏ dòng `TRYON_PROVIDER` là tắt thử đồ bằng ảnh.

## 3. Hôm bảo vệ

**Trước đó vài ngày**

- [ ] Vào trang quản trị → Cài đặt, tăng **Trần webcam toàn hệ thống (giây)** lên khoảng 1.000. Ngày 2026-12-20 đã dùng
      336/400 giây, chỉ còn 3 phiên.
- [ ] Thử mạng ở phòng bảo vệ. Webcam cần khoảng 10 Mbps cả lên lẫn xuống. Chuẩn bị 4G/5G dự phòng.
- [ ] Kiểm tra credit trên trang Modal.
- [ ] Sao lưu dữ liệu (mục 4).

**Trong buổi**

| Lúc | Việc |
| --- | --- |
| Trước 30 phút | Cắm sạc, tắt chế độ ngủ, cắm webcam USB. Chạy `python scripts/dev_up.py`, đăng nhập tài khoản khách |
| Trước 15 phút | Mở terminal thứ hai, chạy `python scripts/webcam_gpu.py on --minutes 45`, đợi `READY` |
| Ngay sau `READY` | Thử một phiên nháp 20 giây để chắc camera và mạng đều ổn |
| Tới lượt demo | Mở sản phẩm → **Thử qua webcam** → **Bật camera & bắt đầu** |
| Xong | Ctrl+C ở cửa sổ GPU, đợi `GPU off` |

Mở sẵn video quay trước để chiếu nếu mạng hỏng.

## 4. Sao lưu và chuyển máy

Git chỉ giữ code. Tài khoản, đơn hàng, cài đặt và ảnh tách nền nằm trong Docker, phải sao lưu riêng.

```
bash scripts/dev_data.sh save ../mirra-export/sao-luu-du-lieu/truoc-bao-ve
```

Khôi phục, trên máy này hoặc máy khác. Lệnh này **xóa dữ liệu đang có** và thay bằng bản sao lưu:

```
bash scripts/dev_data.sh restore ../mirra-export/sao-luu-du-lieu/truoc-bao-ve --yes
```

Sang máy khác còn phải tự chép hai file `core_api/.env` và `ai_service/.env`. Không đưa chúng lên GitHub.

## 5. Lỗi hay gặp

| Triệu chứng | Cách xử lý |
| --- | --- |
| Webcam báo "Chưa mở được webcam" | Chạy `python scripts/webcam_gpu.py status`. Nếu `GPU off` thì bật lên, đợi `READY` rồi thử lại |
| "Trình duyệt không mở được camera nào" | Đóng ứng dụng khác đang dùng camera (Camera, Zoom), rút ra cắm lại webcam USB |
| Webcam laptop chập chờn | Device Manager → Cameras → chuột phải **Integrated Webcam** → Disable device |
| Hết lượt hoặc hết suất webcam | Trang quản trị → Cài đặt, tăng **Webcam: phiên / ngày** hoặc **Trần webcam toàn hệ thống (giây)** |
| Giao diện cũ hoặc vỡ sau khi kéo code | Ctrl+F5. Vẫn lỗi thì tắt web, xóa thư mục `web/.next/dev/cache`, chạy lại `dev_up.py` |
| `Docker did not start` | Mở Docker Desktop, đợi nó chạy xong rồi thử lại |

## 6. Khi sửa code

| Việc | Chạy ở đâu | Lệnh |
| --- | --- | --- |
| Kiểm tra web | `web/` | `pnpm lint`, `pnpm typecheck`, `pnpm test` |
| Kiểm tra backend | `core_api/` hoặc `ai_service/` | `uv run pytest -x`, `uv run ruff check` |
| Lấy code mới nhất | `mirra/` | `git pull` |
| Đưa code lên GitHub | `mirra/` | `git push` |
