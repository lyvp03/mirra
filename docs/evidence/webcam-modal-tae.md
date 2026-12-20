# Webcam trên Modal: giải mã bằng TAE, 30 fps (2026-12-20)

Plan: `docs/plans/webcam-modal-live.md`, ADR 0040. Server: `tryon_gpu`, backend `wearact`, với
`TRYON_GPU_DECODER=tae` (`tryon_gpu/src/tryon_gpu/backends/tae.py`).

## Thay đổi

Runtime streaming của WearAct biến mọi chunk thành ảnh qua `pipeline.vae.decode_to_pixel(latent,
first_chunk=...)` và xóa trạng thái của bộ giải mã bằng `pipeline.vae.clear_cache()`. `tryon_gpu` thay hai hàm này
trên đối tượng VAE đã nạp bằng bộ giải mã nhỏ TAEHV (`taew2_2.pth`, fp16). Không sửa file nào của WearAct.
Bộ mã hóa vẫn là của Wan, nên đầu vào của model không đổi.

## Kiểm tra trên máy nhà (RTX 4060, không tốn tiền)

Cùng 9 latent (33 khung của video mẫu, 832×480), giải mã từng latent như runtime làm:

| | Wan (gốc) | TAE |
|---|---|---|
| Khung mỗi latent | 1, 4, 4, 4, 4, 4, 4, 4, 4 | 1, 4, 4, 4, 4, 4, 4, 4, 4 |
| Kích thước, khoảng giá trị | [1, 4, 3, 480, 832], [-1, 1] | giống Wan |
| PSNR so với camera | 43,8 dB | 38,0 dB |
| PSNR TAE so với Wan | | 38,5 dB |

Ảnh so sánh: `D:\Ly\wearact-results\10_e2e_web_30fps_tae_2026-12-20\so_sanh_camera_wan_tae_cung_latent.png`.

## Đo trên Modal H100 (client dòng lệnh, video mẫu, áo `0_ao_mau.png`)

| Trình duyệt gửi | fps trả về | Độ trễ p50 / p90 | Khung đầu tiên | Mở phiên | Băng thông lên |
|---|---|---|---|---|---|
| 20 fps (máy nguội) | 20,3 | 0,69 / 0,96 s | 1,55 s | 76,9 s | 2,9 Mbps |
| 25 fps | 25,1 | 0,65 / 0,86 s | 1,39 s | 1,0 s | 3,6 Mbps |
| **30 fps** | **30,5** | **0,62 / 0,81 s** | 1,25 s | 1,0 s | **4,4 Mbps** |

Với bộ giải mã Wan, ở 24 fps server đã không theo kịp (`webcam-modal-phase2.md`). Với TAE, server theo kịp 30 fps
và độ trễ còn thấp hơn mức của Wan ở 20 fps (0,84 / 1,02 s).

## Chạy đầu-cuối trên trang Mirra (Chrome, camera giả từ video mẫu)

Đăng nhập, mở "Thử qua webcam" với Raven Mini Dress, bắt đầu, chụp một khung, kết thúc phiên
(`SELFHOST_TRYON_FPS=30`):

- `POST /webcam/sessions` 201 sau 2,1 s (máy nóng), WebSocket tới `*.modal.run`.
- Nhận 654 khung trong 19,9 s, tức khoảng 30 fps (32,9 đo được, vì đầu phiên các chunk về dồn).
- Chụp khung hình trả 201; phiên kết thúc là `CLOSED`, tính đúng số giây đã dùng.

Bằng chứng nằm trong `D:\Ly\wearact-results\10_e2e_web_30fps_tae_2026-12-20\`: video quay màn hình, ảnh chụp,
`log.txt`, ba video của client ở 20/25/30 fps. Lần chạy 20 fps với bộ giải mã Wan nằm trong `9_e2e_web_20fps_2026-12-20\`.

## Hai lỗi lần test bằng trình duyệt tìm ra (đã sửa)

1. ai-service trong Docker không tải được ảnh sản phẩm: `tryon_image_url` mang địa chỉ `127.0.0.1:9000` dành cho
   trình duyệt. `create_image_fetcher` đổi địa chỉ đó sang `MINIO_ENDPOINT`.
2. Trình duyệt bỏ `POST /webcam/sessions` sau 15 s, trong khi máy nguội cần 76–86 s. Phiên bị bỏ trống rồi hết hạn
   và vẫn tính mất lượt trong ngày. Giờ trang chờ tới 130 s (ai-service chờ `tryon_gpu` 120 s).

## Kết luận

`TRYON_GPU_DECODER=tae` (mặc định) và `SELFHOST_TRYON_FPS=30`. Muốn hình nét hơn một chút thì deploy với
`TRYON_GPU_DECODER=wan` và đặt `SELFHOST_TRYON_FPS=20`. Chi phí đo TAE khoảng 0,3 USD.
