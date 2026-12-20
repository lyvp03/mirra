# Plan: thử đồ webcam real-time bằng WearAct tự host trên Modal (UC33), rev 1, 2026-12-19

Trạng thái: **đề xuất, chủ dự án đã đồng ý lên plan** (2026-12-19: "ok vậy lên plan làm đi, chú ý chỉ bật
modal trong lúc cần thiết để tối ưu chi phí"). Plan này nối tiếp phương án E của `webcam-self-host-and-scaling.md`
và `webcam-selfhost-local.md` (mục 4, bước 5). Trước khi viết code phải ghi **ADR 0040**: provider webcam
`selfhost` (WearAct trên Modal) chạy song song với iKawn của ADR 0033. B6 `4-3` (`RealtimeTryOnProvider`) và
B5 `5-4` giữ nguyên.

Thiết kế liên quan: B1 `UC33`, `6-1`; B5 `5-4`; B6 `4-3`; ADR 0014, 0023, 0033.

## 1. Căn cứ (đo ngày 2026-12-19)

| Chạy ở đâu | Cấu hình | fps | Mỗi chunk 8 khung hình | Real-time? |
| --- | --- | --- | --- | --- |
| RTX 4060 của chủ dự án | FP8 tự viết, 672×384 | 3,5 | 2,3 s | không |
| Modal L40S (khoảng 2 USD/giờ) | BF16, 480p | 15,6 | 0,5 s | vừa đủ |
| **Modal H100 (khoảng 4,3 USD/giờ)** | **BF16, 480p** | **khoảng 31–32** | **0,25 s** | **có** |

Số đo dùng runner tuần tự (`scripts/wearact_lowmem.py`). Server chính thức của WearAct
(`demo/src/streamedit/backends/wan_session.py`, `WanV2VStreamingSession`) chạy mã hóa, khử nhiễu và giải mã song
song trên nhiều CUDA stream, có CUDA graph, nên có thể nhanh hơn và trễ ít hơn.

Credit: gói Starter của Modal có **30 USD mỗi tháng**, tức khoảng 7 giờ H100. Mọi quyết định dưới đây nhằm để
H100 **chỉ chạy khi có người đang thử đồ, khi đang test có chủ đích, hoặc khi đang demo**.

## 2. Nguyên tắc tiết kiệm chi phí

1. **Mặc định về 0 máy.** `min_containers=0`, `max_containers=1`, `scaledown_window=60` s. App đã deploy mà
   không có container nào chạy thì không tốn tiền. Hết phiên khoảng 60 giây là máy tắt.
2. **Một GPU, một phiên.** `max_containers=1`; container nhận nhiều request cùng lúc
   (`@modal.concurrent(max_inputs=16)`, vì WebSocket và các lần gọi của ai-service phải dùng chung một máy),
   còn `SessionManager` của `tryon_gpu` chỉ cho mở một phiên: người thứ hai bị từ chối ngay (409, rồi thành `REALTIME_PROVIDER_ERROR`) và trang gợi ý thử đồ bằng ảnh (UC12). Không bao giờ
   tự mở thêm GPU thứ hai.
3. **Khởi động nguội: cách B + C, cộng D cho buổi bảo vệ** (chủ dự án chọn, 2026-12-19). Bật máy theo cách
   chỉ khi khách bấm "Bắt đầu" (cách A) bắt khách chờ khoảng 20–45 s.
   - **B. Memory/GPU snapshot của Modal:** khôi phục trạng thái đã nạp model thay vì nạp lại; mục tiêu còn
     khoảng 5–15 s. **Đã thử ở giai đoạn 2 và bỏ:** hai lần khởi động liên tiếp đều tạo snapshot mới thay vì
     khôi phục, và sau khi chụp, model chỉ còn 2,4 fps (`docs/evidence/webcam-modal-phase2.md`). Giữ C và D.
   - **C. Hâm nóng từ lúc khách mở hộp thoại webcam:** web gọi `POST /ai/v1/webcam/warm` (ai-service), ai-service
     gọi `POST /v1/warm` của Modal mà không chờ trả lời, nên máy khởi động trong lúc khách đọc lời đồng ý và cấp
     quyền camera. Đã kiểm tra ở giai đoạn 2: bên gọi bỏ đi sau 3 s, Modal vẫn bật máy, khoảng 76 s sau model
     sẵn sàng và mở phiên chỉ mất 1,3 s. Việc này không mở phiên, không giữ chỗ và không tính vào giới hạn phiên trong ngày. Mỗi lần
     mở hộp thoại rồi bỏ đi tốn khoảng 1,5–2 phút H100 (khoảng 0,1–0,15 USD). Chặn lạm dụng: mỗi người dùng
     hâm nóng tối đa 1 lần mỗi 2 phút, và chỉ khi provider là `selfhost`. Khác với mục "Not done" của ADR 0033:
     ở đây không tạo phiên trả tiền trước khi khách bấm Bắt đầu, chỉ bật máy.
   - **D. Chế độ demo** (mục 5): giữ máy sẵn trong buổi bảo vệ, bật khoảng 5 phút trước phần demo, tắt ngay sau
     đó.
   - Nếu khách vẫn phải chờ (máy chưa kịp nóng), trang dùng lại màn hình "đang khởi động" sẵn có của iKawn
     (camera của khách cùng thanh tiến trình).
4. **Chặn cứng phía server:**
   - phiên dài tối đa `max_seconds` (20 s, B1 6-1), tính từ khung hình đầu tiên trả về;
   - không nhận khung hình nào trong 5 s thì đóng WebSocket;
   - mỗi lần gọi có `timeout` của Modal;
   - một phiên được mở mà không có WebSocket nào kết nối trong 30 s thì bị hủy.
5. **Chế độ demo có hạn giờ.** Script `scripts/modal_live.py warm --minutes 60` đặt `min_containers=1` để
   máy luôn sẵn sàng trong buổi bảo vệ, rồi tự trả về 0 khi hết giờ. Lệnh `cold` trả về 0 ngay. API để đổi
   số máy tối thiểu lúc đang chạy cần kiểm tra ở giai đoạn 2 (`update_autoscaler` trong SDK 1.x).
6. **Phát triển trên máy nhà, không trên Modal.** Server dùng chung một giao thức cho ba backend: `fake`
   (không cần GPU), `local` (RTX 4060, FP8, khoảng 3,5 fps) và `wearact` (H100). Gần như toàn bộ việc lập trình
   và test chạy trên `fake` hoặc `local`; Modal chỉ dùng ở giai đoạn 2 và 4.
7. **Khởi động nguội ngắn hơn thì tốn ít hơn:**
   - trọng số nằm sẵn trong volume `wearact-data` (đã có);
   - runtime gốc của WearAct vẫn nạp T5 (11 GB) cùng model; bỏ T5 bằng embedding tính trước sẽ phải can thiệp
     vào code WearAct, nên chưa làm (khởi động nguội đo được 76–86 s);
   - memory snapshot / GPU snapshot: đã thử và bỏ (cách B ở mục 3).
8. **Theo dõi và công tắc khẩn cấp:**
   - đặt giới hạn hoặc cảnh báo chi tiêu của workspace trong trang Settings của Modal, nếu gói Starter có;
     chủ dự án tự làm;
   - mỗi phiên ghi `model_id = "selfhost:wearact-h100"` với đơn giá theo giây vào bảng chi phí AI;
   - `modal app stop mirra-wearact-live` tắt hẳn app;
   - `REALTIME_PROVIDER=ikawn` (hoặc để trống) chuyển webcam về iKawn hoặc tắt webcam mà không phải deploy lại
     gì.

Chi phí ước tính cho một phiên đứng riêng lẻ: khởi động nguội khoảng 30–60 s, cộng 20 s thử đồ, cộng 60 s chờ
tắt, tức khoảng 2 phút H100, **khoảng 0,15 USD**. Các phiên liền nhau dùng chung một máy đang chạy.

Buổi bảo vệ: `warm --minutes 30` khoảng 5 phút trước phần demo, `cold` ngay sau đó, tốn **khoảng 1–2 USD**.
Mạng dự phòng là 4G; nếu Modal gặp sự cố thì đổi `REALTIME_PROVIDER=ikawn` hoặc trình diễn thử đồ bằng ảnh.

## 3. Kiến trúc

```
trình duyệt ──REST──▶ ai-service ──REST (service key)──▶ Modal: mirra-wearact-live (H100, 0..1 máy)
     │                                                     ▲
     └──────── WebSocket wss:// (JPEG lên, JPEG về) ───────┘  token HMAC theo phiên, hết hạn sau max_seconds + 120 s
```

1. **Modal app `mirra-wearact-live`** (`tryon_gpu/modal_app.py`):
   - class `WearActLive`, `gpu="H100"`;
   - `@modal.enter` nạp model BF16 cùng giải mã TAE, và các embedding prompt có sẵn trong volume;
   - `@modal.asgi_app()` phục vụ FastAPI.
   Khóa dịch vụ lấy từ Modal Secret `mirra-wearact` (biến `TRYON_GPU_SERVICE_KEY`; cùng giá trị với
   `SELFHOST_TRYON_KEY` trong `ai_service/.env`), không có trong code.
2. **Giao thức** (giống mục 3 của `webcam-selfhost-local.md`):
   - `POST /v1/sessions` (header service key; body gồm ảnh quần áo, loại đồ, `max_seconds`) trả về
     `{id, token, ws_url}`. Nếu máy đang nguội, lần gọi này chờ khởi động xong mới trả lời; adapter đặt timeout
     khoảng 120 s.
   - `WS /v1/stream?token=…`: trình duyệt gửi JPEG 832×480 (khung ngang) **30 lần mỗi giây** với bộ giải mã TAE (khoảng 4,4 Mbps lên;
     với bộ giải mã Wan chỉ 20 lần, vì ở 24 fps server không theo kịp), server trả
     JPEG theo từng chunk.
   - `POST /v1/sessions/{id}/end`: gọi lại nhiều lần cũng không lỗi.
   - `GET /v1/sessions/{id}` trả về `used_seconds` của server, đây là số dùng để tính tiền.
   - `POST /v1/warm` (header service key): trả 202 ngay. Nó chỉ để Modal bật máy và nạp model (cách C ở
     mục 2), không mở phiên.
   - ai-service thêm `POST /ai/v1/webcam/warm` cho trình duyệt. Đây là phần bổ sung vào B5 `5-4`, ghi trong
     ADR 0040; nó trả 204 và không làm gì khi provider không phải `selfhost`.
3. **Lõi streaming:** dùng lại `WanRuntime` và `WanV2VStreamingSession` của WearAct (`push_frame`, tính song song
   trên nhiều stream). Code của WearAct được dùng nguyên, không sửa (giấy phép ND), qua một lớp
   `StreamingTryOn` của mình. Nếu lớp đó không hợp thì quay về runner tuần tự đã đo được 31 fps.
4. **ai_service:** `SelfhostRealtimeProvider` (`REALTIME_PROVIDER=selfhost`, `SELFHOST_TRYON_URL`,
   `SELFHOST_TRYON_KEY`), `startup_seconds = 90`, đơn giá `selfhost:wearact-h100` khoảng 0,0012 USD/s.
5. **web:** `connectSelfhost` trong `web/src/lib/tryon/realtime.ts` (canvas → JPEG → WebSocket → canvas →
   `captureStream()`), đếm giây từ khung hình đầu tiên trả về. CSP thêm origin của Modal (`*.modal.run`).
6. **Lời đồng ý (ADR 0014):** video webcam được gửi tới **Modal Inc. (Mỹ)** để xử lý. Đây là bên thứ ba,
   nên đoạn về webcam phải nêu tên Modal khi `selfhost` đang bật. Chủ dự án quyết định có tăng
   `tryon.terms_version` hay không.
7. **Giấy phép:** trọng số WearAct là CC BY-NC-ND 4.0, chỉ dùng cho đồ án phi thương mại. Ghi rõ điều này trong
   ADR 0040 và trong báo cáo.

## 4. Các giai đoạn và chi phí Modal dự kiến

| Giai đoạn | Việc | Chạy ở đâu | Modal (USD) |
| --- | --- | --- | --- |
| 0 | Đọc `WanV2VStreamingSession`; chốt giao thức; viết nháp ADR 0040 để chủ dự án duyệt | máy nhà | 0 |
| 1 | `tryon_gpu/`: FastAPI, phiên, token, các mốc chặn, backend `fake` và `local` (RTX 4060); unit test | máy nhà, Docker | 0 |
| 2 | **Xong (2026-12-19).** Deploy `mirra-wearact-live`; client dòng lệnh phát video mẫu lên Modal, đo fps, độ trễ đầu-cuối từ Việt Nam, thời gian khởi động nguội; thử snapshot; kiểm tra máy tự tắt. Kết quả: `docs/evidence/webcam-modal-phase2.md` | Modal H100 | **1,59 (thực tế)** |
| 3 | **Xong (2026-12-20).** `SelfhostRealtimeProvider`, `/webcam/warm`, `connectSelfhost` (20 fps, gửi `fps` từ ai-service), bảng giá, CSP `*.modal.run`, điều khoản `2026-12-modal`; unit/integration test (ghi chú triển khai ở cuối ADR 0040) | máy nhà | 0 |
| 4 | **Phần lớn xong (2026-12-20).** Chạy đầu-cuối trên trang Mirra bằng Chrome và camera giả: mở phiên, chiếu, chụp khung, kết thúc, ở 20 fps (Wan) và 30 fps (TAE); phiên thứ hai bị từ chối. Sửa 2 lỗi: ảnh sản phẩm trong Docker, timeout mở phiên. Chuyển sang TAE, 30 fps (`docs/evidence/webcam-modal-tae.md`). Còn lại: chủ dự án thử bằng camera thật | Modal H100 | **khoảng 1 (thực tế)** |
| 5 | Script `warm` / `cold`; tài liệu vận hành; ADR 0040 hoàn chỉnh | máy nhà | 0 |
| — | Buổi bảo vệ: `warm --minutes 30` sát phần demo, `cold` ngay sau | Modal H100 | khoảng 1–2 |

Giai đoạn so sánh với iKawn và tập dượt demo đã được bỏ (chủ dự án, 2026-12-19).

**Tổng dự kiến khoảng 4–6 USD trên 30 USD.** Mỗi lần dùng Modal ở giai đoạn 2 và 4, tôi báo trước việc sẽ
chạy và mức chi ước tính.

## 5. Kiểm thử

- `tryon_gpu` (backend `fake`, không cần GPU):
  - tạo và kết thúc phiên;
  - từ chối phiên thứ hai;
  - token sai hoặc hết hạn;
  - chặn khi hết `max_seconds`;
  - đóng kết nối khi 5 s không có khung hình;
  - hủy phiên không có WebSocket sau 30 s;
  - `used_seconds` tính từ khung hình đầu tiên trả về.
- ai_service: `SelfhostRealtimeProvider` chạy với HTTP server giả (409 thành `REALTIME_PROVIDER_ERROR`, timeout
  khởi động, gọi kết thúc nhiều lần, `used_seconds`); các test WC-01 đến WC-08 với provider mới.
- web: `connectSelfhost` với WebSocket giả.
- Không test tự động nào gọi Modal. Các lần đo trên Modal là script chạy tay, ghi kết quả vào `docs/evidence/`.

## 6. Điểm còn mở

1. Gói Starter có chọn được vùng máy chủ gần Việt Nam không (để giảm độ trễ), và có thêm hệ số giá không.
2. API đổi `min_containers` lúc đang chạy (chế độ demo): kiểm tra ở giai đoạn 5. GPU snapshot: đã trả lời,
   không dùng được (giai đoạn 2).
3. Gói Starter có giới hạn chi tiêu cứng hay chỉ có cảnh báo.
4. Đã trả lời: dùng runtime gốc; thay bộ giải mã Wan bằng TAE (gắn từ ngoài, không sửa file WearAct) thì một H100
   theo kịp 30 fps thay vì 20 (`docs/evidence/webcam-modal-tae.md`).
