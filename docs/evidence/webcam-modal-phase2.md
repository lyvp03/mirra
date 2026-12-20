# Giai đoạn 2: đo `mirra-wearact-live` trên Modal H100 (2026-12-19)

Plan: `docs/plans/webcam-modal-live.md`, ADR 0040. Server: `tryon_gpu/modal_app.py` với backend `wearact`
(runtime streaming gốc của WearAct, VAE gốc, CUDA graphs). Client: `scripts/tryon_live_client.py`, chạy
trong Docker trên máy nhà ở Việt Nam. Video `dance_01` đặt vào khung 832×480 (khung ngang có viền), áo mẫu
là áo tweed, loại `tops`, JPEG chất lượng 80 gửi lên.

## Kết quả

| Lần đo | Mở phiên | Khung đầu tiên | fps trả về | Độ trễ p50 / p90 | Khung gửi / nhận |
|---|---|---|---|---|---|
| 24 fps, 20 s, máy nóng | 1,2 s | 1,6 s | 22,8 | 2,8 / 3,3 s (*) | 480 / 409 |
| **20 fps, 15 s, máy nóng** | 1,0 s | 1,5 s | **20,0** | **0,84 / 1,02 s** | 300 / 289 |
| 16 fps, 15 s, máy nóng | 1,1 s | 1,5 s | 16,3 | 0,86 / 1,02 s | 240 / 229 |
| 20 fps sau `POST /v1/warm` | 1,3 s | 2,0 s | 21,4 | 1,17 / 1,94 s | 160 / 149 |
| 20 fps, máy nguội (cấu hình cuối) | 86 s | 1,8 s | 20,4 | 1,07 / 1,51 s | 240 / 229 |
| 20 fps sau GPU snapshot | 112 s | 4,2 s | 2,4 | 18 / 29 s | 137 / 69 |

(*) Ở 24 fps server không theo kịp (khoảng 23 fps), hàng đợi đầy và bỏ khung, nên việc ghép khung k với khung
k bị lệch và số độ trễ bị phóng đại. Số khung nhận thiếu ở các lần khác là phần chunk cuối chưa đủ 8 khung.

- **Khởi động nguội:** 76,5 s từ request đầu tiên đến `/health` (nạp model 64 s, warmup 9,6 s với 19 CUDA
  graph). Cùng con số khi bật bằng `/v1/warm`.
- **Băng thông lên:** khoảng 2,9 Mbps ở 20 fps (khoảng 3,5 Mbps ở 24 fps).
- **Tự tắt:** container biến mất khoảng 2 phút sau request cuối (60 s `scaledown_window` cộng thời gian Modal
  dọn dẹp).
- **Chất lượng:** áo tweed được mặc lên người nhảy, giữ ổn định khi chuyển động
  (`out/live/fps20/output.mp4`, `D:\Ly\wearact-results\7_modal_live_20fps.mp4`).

## Kết luận

1. **Trình duyệt gửi 20 fps.** Đó là tốc độ runtime gốc theo kịp trên một H100. Độ trễ từ lúc gửi đến lúc
   nhận là khoảng 0,8–1 s khi máy nóng.
2. **Cách C dùng được:** gọi `POST /v1/warm` rồi bỏ đi sau 3 s, Modal vẫn bật máy và nạp xong model trong
   khoảng 76 s. Mở phiên sau đó mất 1,3 s.
3. **Bỏ cách B (GPU snapshot):** hai lần khởi động nguội liên tiếp đều tạo snapshot mới thay vì khôi phục
   (102 s và 112 s), và sau khi chụp, model chỉ chạy được 2,4 fps. Snapshot tắt mặc định
   (`TRYON_GPU_MODAL_SNAPSHOT=0`).
4. `startup_seconds = 90` của adapter khớp với thời gian khởi động nguội đo được (76–86 s).

## Chi phí

`modal billing report --for today`: `mirra-wearact-live` **1,59 USD**, gồm cả hai lần khởi động bị lỗi do
sai đường dẫn model và hai lần thử snapshot. Tổng tháng này: 1,76 USD trên 30 USD.
