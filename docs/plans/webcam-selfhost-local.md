# Plan: tự host model thử đồ qua webcam trên máy của chủ dự án (UC33), rev 1, 2026-12-19

Trạng thái: **đề xuất, chờ chủ dự án chọn phương án ở mục 2**. Plan này thu hẹp
`webcam-self-host-and-scaling.md` (rev 1, 2026-12-14) về một máy duy nhất. Phương án được chọn sẽ ghi vào
ADR 0040 trước khi viết code, vì nó thay provider webcam của ADR 0033. B6 `4-3` (`RealtimeTryOnProvider`)
và B5 `5-4` giữ nguyên.

Thiết kế liên quan: B1 `UC33`, `6-1`; B5 `5-4`; B6 `4-3`; ADR 0014 (lời đồng ý phải nêu tên mọi bên xử lý
dữ liệu), 0023, 0033.

## 1. Cấu hình máy và model nào chạy được

| Thành phần | Giá trị (đo ngày 2026-12-19) |
| --- | --- |
| GPU | RTX 4060, 8 GB (còn trống khoảng 6,7 GB khi đang mở desktop, Chrome, Discord, Steam), kiến trúc Ada sm_89, hỗ trợ FP8 |
| CPU / RAM | i5-14400F, 10 nhân / 16 GB |
| Ổ đĩa | C: trống 184 GB, D: trống 44 GB |
| GPU trong container | Docker Desktop chạy trên WSL2 (distro `docker-desktop` đang chạy); chưa kiểm tra việc chuyển GPU NVIDIA vào container |

Các model mã nguồn mở (tra cứu ngày 2026-12-19):

| Model | Real-time? | Bộ nhớ và tốc độ đã công bố | Giấy phép | Trên GPU này |
| --- | --- | --- | --- | --- |
| WearAct-480p, bản chính thức (PyTorch) | có, dạng streaming; đầu vào là camera và một ảnh quần áo, không cần mask hay pose | checkpoint bf16 nặng 9,31 GiB; đỉnh 28,4 GiB (17,8 GiB nếu bỏ T5) trên RTX 5090, đạt 8,4 fps | trọng số CC BY-NC-ND 4.0; model gốc Wan2.2-TI2V-5B là Apache-2.0 | **không đủ bộ nhớ** |
| WearAct-480p, engine FP8 C++/CUDA của bên thứ ba | có | RTX 4090: 24,5 fps với 10,6 GiB; 40 fps ở 384×672 với 9,3 GiB | engine Apache-2.0; trọng số là bản lượng tử hóa của model có giấy phép ND (chưa rõ có hợp lệ không) | **không đủ bộ nhớ** (8 GB) |
| LiveMirror (arXiv 2611.30461) | hiển thị 25 fps bằng cách warp các keyframe CatVTON sinh bất đồng bộ | một GPU 16 GB | chưa tìm thấy code và trọng số | dùng lại được ý tưởng, không dùng được model |
| FASHN VTON v1.5 | chỉ ảnh tĩnh, không cần mask | trọng số khoảng 2 GB | Apache-2.0 | vừa bộ nhớ; mất vài giây mỗi ảnh, cần đo |
| CatVTON | chỉ ảnh tĩnh | dưới 8 GB | CC BY-NC-SA 4.0 (chỉ dùng cho đồ án) | vừa bộ nhớ; cần đo |

**Hiện chưa có model mã nguồn mở nào thử đồ real-time thật sự (từ 15 fps trở lên) trên card 8 GB.** WearAct
cần GPU tối thiểu khoảng 12 GB, thực tế là RTX 4090 24 GB trở lên. Nó cũng chỉ chạy trên Linux, nên trên
máy này phải chạy qua WSL2.

## 2. Phương án để chủ dự án chọn

| Phương án | Khách hàng thấy gì | Chạy trên | Công sức | Rủi ro |
| --- | --- | --- | --- | --- |
| **A. Gần real-time trên máy này** | camera của mình chạy mượt 25 fps; quần áo hiện trên một keyframe mới mỗi 1 đến 3 giây, được warp theo chuyển động của camera giữa hai keyframe (ý tưởng của LiveMirror, dùng FASHN VTON v1.5) | RTX 4060 | khoảng 2 tuần | chưa biết tốc độ sinh keyframe cho đến khi đo ở giai đoạn 0; khi cử động nhanh, phần warp trông sai |
| **B. Tự host WearAct trên GPU thuê** | thử đồ real-time thật, 480p, từ 20 fps | RTX 4090 thuê theo giờ (RunPod hoặc Vast, khoảng 0,3 đến 0,7 USD/giờ), chỉ bật khi thử nghiệm và bảo vệ | khoảng 1,5 tuần | CC BY-NC-ND: dùng cho đồ án phi thương mại thì được, cho shop thật thì không; độ trễ khoảng 0,5 đến 1,6 giây; phải vận hành một máy Linux có GPU |
| **C. A rồi B, đặt sau một router** | dùng B khi GPU thuê đang bật, không thì A, không nữa thì iKawn | cả hai | A + B + 3 ngày | nhiều việc nhất; đổi lại đồ án có phần so sánh: tự host với API, GPU tại chỗ với GPU đám mây |
| D. Mua card 16 GB hoặc 24 GB | như B, nhưng chạy trên máy này | GPU mới | như B | tốn tiền; chưa có báo cáo engine FP8 chạy vừa trên card 16 GB |
| E. WearAct trên Modal (thêm 2026-12-19) | như B; chạy BF16 đầy đủ ở 480p | GPU serverless của Modal (L40S khoảng 2 USD/giờ, H100 khoảng 4 USD/giờ, tính theo giây); gói Starter có 30 USD credit mỗi tháng, tức khoảng 15 giờ L40S hoặc 7 giờ H100 | khoảng 1 tuần (code đo đã có: `scripts/modal_wearact.py`) | khởi động nguội mất thời gian nạp khoảng 23 GB trọng số; giữ máy luôn sẵn sàng thì tốn credit; độ trễ mạng từ Việt Nam tới vùng của Modal; vẫn chịu giấy phép CC BY-NC-ND |

Khuyến nghị: **làm A trước**, vì đây là phương án duy nhất chạy được trên máy này đúng như yêu cầu. Sau đó
làm thêm B nếu buổi bảo vệ cần một luồng real-time thật. Các phương án dùng chung giai đoạn 1, 3 và 4 bên
dưới, nên không có phần việc nào bị bỏ phí.

## 3. Kiến trúc (chung cho mọi phương án)

```
trình duyệt ──REST──▶ ai-service ──REST──▶ tryon-gpu   (tạo phiên, kết thúc, số giây đã dùng; ảnh quần áo gửi giữa hai server)
     │                                        ▲
     └───────── WebSocket (khung hình JPEG) ──┘  token cấp riêng cho từng phiên, đi qua Caddy /tryon/ws
```

1. **Dịch vụ mới `tryon_gpu/`** (Python 3.12, FastAPI, PyTorch CUDA), có image riêng, thuộc compose profile
   `gpu`, khai báo GPU NVIDIA trong `deploy.resources.reservations.devices`. Dịch vụ giữ một model trong bộ
   nhớ và chỉ phục vụ **một phiên mỗi lúc** (có khóa). Yêu cầu tạo phiên thứ hai nhận 409, adapter đổi thành
   `REALTIME_PROVIDER_ERROR`, giống cách `queue: false` của iKawn đang làm.
   - `POST /v1/sessions` (dùng service key; gửi ảnh quần áo và `max_seconds`) trả về `{id, token, ws_path}`.
   - `POST /v1/sessions/{id}/end`: 404 và 409 nghĩa là phiên đã kết thúc rồi.
   - `GET /v1/sessions/{id}` trả về `used_seconds`, tính từ khung hình đầu tiên gửi về. Số tính tiền là số của
     server, không cần số do trình duyệt báo (mục 5 của ADR 0033).
   - `WS /v1/stream?token=…`: trình duyệt gửi khung hình JPEG, dịch vụ trả lại khung hình JPEG. Dịch vụ tự
     đóng socket khi hết `max_seconds`, đáp ứng yêu cầu chặn phía server của B1 6-1.
   - Model nằm sau một interface `StreamingTryOn` (`load`, `start(garment)`, `push(frame) -> frame`). Có ba
     bản cài đặt: `KeyframeTryOn` (phương án A), `WearActTryOn` (phương án B) và `FakeTryOn` để test.
2. **ai_service: `SelfhostRealtimeProvider`** (`adapters/selfhost_realtime.py`) cài đặt
   `RealtimeTryOnProvider`, interface không đổi.
   - Cấu hình: `REALTIME_PROVIDER=selfhost`, `SELFHOST_TRYON_URL`, `SELFHOST_TRYON_KEY`.
   - `model_id = "selfhost:<model>"`, đơn giá 0 USD trong bảng giá. Đồ án báo cáo riêng tiền điện và tiền
     thuê GPU.
   - `startup_seconds` lấy theo thời gian khởi động nóng đo được ở giai đoạn 0.
   - `provider_session.provider = "selfhost"`, kèm `token` và URL luồng. Không cần presign ảnh quần áo.
3. **web: `connectSelfhost`** trong `web/src/lib/tryon/realtime.ts`:
   - vẽ camera lên một canvas và gửi khung hình JPEG (chất lượng 0,7, với tốc độ mà dịch vụ yêu cầu);
   - vẽ khung hình trả về lên canvas thứ hai và đưa `canvas.captureStream()` cho `onRemoteStream`;
   - đếm giây từ khung hình trả về đầu tiên, giống iKawn.

   CSP thêm origin của WebSocket. Khi `availability.provider = "selfhost"`, trang dùng thông báo "đang kết
   nối" ngắn.
4. **Lời đồng ý (ADR 0014).** Với `selfhost`, không bên thứ ba nào thấy hình ảnh từ camera. Đoạn về webcam
   phải nói video được xử lý trên server của chính Mirra và không lưu lại. Có hai cách: nội dung đổi theo
   provider đang dùng, hoặc chủ dự án tăng `tryon.terms_version`.

## 4. Các giai đoạn

**Giai đoạn 0: đo trên máy này (1 đến 2 ngày). Đây là điểm quyết định cho phương án A.**
1. Kiểm tra GPU trong Docker: `docker run --rm --gpus all nvidia/cuda:12.8.0-base-ubuntu24.04 nvidia-smi`.
2. Chạy FASHN VTON v1.5 và CatVTON trên 4060. Đo số giây mỗi ảnh ở 384×512 và 768×1024, với 10, 20 và
   30 bước, kèm VRAM đỉnh. Script đặt ở `scripts/bench_tryon_gpu.py`, kết quả lưu vào `docs/evidence/`.
3. Điều kiện để đi tiếp: sinh được một keyframe trong **tối đa 3 giây** ở độ phân giải nhìn chấp nhận được.
   Nếu không đạt, phương án A chỉ giống trình chiếu ảnh chứ không giống gương, và chủ dự án chọn giữa B, D
   hoặc giữ iKawn.
4. **Thử WearAct đã quantize trên 4060** (thêm ngày 2026-12-19, khoảng 1 ngày, chạy trong WSL2 hoặc container
   Linux):
   - Bản FP8 có sẵn và một bản INT4 tự quantize (chỉ dùng trên máy này; giấy phép ND cấm chia sẻ bản đã sửa).
   - Độ phân giải 384×672; prompt T5 mã hóa một lần rồi giữ trên CPU; đóng các chương trình đang dùng GPU.
   - Đo: VRAM đỉnh, fps ổn định, độ trễ, và chất lượng quần áo trên cùng một video thử so với bản BF16 (nếu có
     số liệu công bố).
   - Ước tính trước khi đo: INT4 cần khoảng 6,5–7,5 GB, tốc độ khoảng 5–8 fps.
   - Điều kiện: **từ 10 fps trở lên** và quần áo còn giữ được chi tiết, thì phương án "WearAct trên máy này"
     thay cho A. Nếu không đạt thì giữ A như plan.
   - Kết quả đo ngày 2026-12-19 (video mẫu `dance_01`, khung dọc 672×384, 37 khung hình, so với bản chuẩn
     BF16 chạy offload; script `scripts/wearact_lowmem.py`):

     | Cấu hình | fps ổn định | Chunk đầu | VRAM đỉnh | PSNR / SSIM so với BF16 |
     | --- | --- | --- | --- | --- |
     | BF16 offload từng block (bản chuẩn) | 0,54 | 30 s | 3,2 GB | — |
     | INT4 tinygemm + giải mã TAE | 1,91 | 8,6 s | 5,7 GB | 24,4 dB / 0,895 (mặt nhòe, áo nhiễu) |
     | **FP8 W8A8 tự viết + 10 block để trên RAM + giải mã TAE** | **3,46** | **5,9 s** | 6,3 GB | **41,4 dB / 0,991** |
     | FP8 torchao, VAE gốc, hoặc chỉ 7 block trên RAM | — | — | hết VRAM | — |

     Kết luận: FP8 giữ chất lượng gần như BF16, còn INT4 thì không. Tốc độ 3,5 fps với độ trễ vài giây,
     **không đạt điều kiện 10 fps**. Trên máy này WearAct chỉ chạy được kiểu gần real-time, có giật.
5. **Thử WearAct trên Modal** (phương án E, thêm ngày 2026-12-19): `scripts/modal_wearact.py` chạy cùng runner
   đó trên L40S và H100, ở BF16 và FP8, với độ phân giải 480p. Đo fps, thời gian khởi động nguội và chi phí
   mỗi lần chạy. Nếu H100 hoặc L40S đạt từ 15 fps trở lên, bước tiếp theo là một endpoint WebSocket trên
   Modal cho webcam, đặt sau `SelfhostRealtimeProvider` (mục 3).
   - Kết quả đo ngày 2026-12-19 (`dance_01`, 480p dọc 832×480, 61 khung hình, giải mã TAE):

     | GPU Modal | Cấu hình | fps ổn định | Mỗi chunk 8 khung hình | Chunk đầu | VRAM đỉnh |
     | --- | --- | --- | --- | --- | --- |
     | L40S | BF16 | 15,6 | khoảng 0,5 s | 2,1 s | 13,9 GB |
     | L40S | FP8 tự viết | 10,1 | khoảng 0,8 s | 2,8 s | 9,2 GB |
     | **H100** | **BF16** | **khoảng 31–32 sau khi khởi động** (trung bình 19,4 tính cả mấy chunk đầu) | **khoảng 0,25 s** | 3,8 s | 13,9 GB |

     Kết luận: **H100 đạt real-time** ở 480p với BF16 đầy đủ; L40S vừa đủ 15 fps. FP8 tự viết chậm hơn BF16
     trên GPU lớn, vì phần quantize activation tốn thêm thời gian. Độ trễ thật của một webcam còn phải cộng
     đường mạng tới Modal và thời gian khởi động nguội (nạp model khoảng 7–13 s, chưa tính khởi động
     container).

**Giai đoạn 1: dịch vụ `tryon-gpu` với `FakeTryOn` (2 đến 3 ngày).** REST, WebSocket, khóa một phiên, chặn
khi hết giờ, đếm số giây đã dùng, service key và token theo phiên. Viết unit test với model giả; thêm service
vào compose dưới profile `gpu`.

**Giai đoạn 2a (phương án A): `KeyframeTryOn` (4 đến 5 ngày).**
1. Một luồng worker chạy FASHN VTON trên khung hình mới nhất của camera mỗi khi GPU rảnh. Các khung hình ở
   giữa bị bỏ qua.
2. Giữa hai keyframe: lấy pose landmark bằng MediaPipe cho khung hình gốc của keyframe và cho khung hình hiện
   tại. Phần quần áo trong keyframe được warp theo pose hiện tại (affine từng mảnh trên các landmark vùng thân)
   rồi hòa trộn vào. Khi pose không đủ tin cậy thì giữ nguyên keyframe gần nhất.
3. Đo: fps hiển thị, khoảng cách giữa hai keyframe, VRAM, độ trễ từ camera tới màn hình.

**Giai đoạn 2b (phương án B): `WearActTryOn` (4 đến 5 ngày).**
1. Dùng một máy Linux có GPU (RTX 4090 thuê). Chạy trọng số chính thức ở BF16 với `--single-gpu`. Mã hóa
   prompt T5 một lần rồi giữ trên CPU. Đo fps và bộ nhớ; nếu 480×832 dưới 15 fps thì thử 384×672.
2. Chỉ dùng engine FP8 nếu chủ dự án chấp nhận điểm chưa rõ về giấy phép ở mục 1.
3. ai-service gọi máy GPU qua `SELFHOST_TRYON_URL` (HTTPS); trình duyệt kết nối qua URL WebSocket của nó.

**Giai đoạn 3: adapter trong ai_service và connector phía web (3 ngày).** Làm mục 3.2 và 3.3, công tắc trong
composition, dòng trong bảng giá, nội dung lời đồng ý và ADR 0040.

**Giai đoạn 4 (chỉ với phương án C): `RoutingRealtimeProvider` (3 ngày).** Làm theo mục 3 và 4 của
`webcam-self-host-and-scaling.md`: ref có tiền tố, `model_id` theo từng phiên, availability và
`startup_seconds` lấy từ router.

**Giai đoạn 5: số liệu cho đồ án (2 ngày).** Dùng cùng 10 món đồ và 2 người (chủ dự án, và một ảnh người mẫu
làm camera giả), chạy trên iKawn và trên đường tự host. Ghi lại: fps, thời gian tới khung hình đầu tiên, độ
trễ, chi phí mỗi phiên 20 giây, một video so sánh song song, và điểm đánh giá của 5 người xem.

## 5. Kiểm thử

- `tryon_gpu`:
  - tạo và kết thúc phiên;
  - từ chối phiên thứ hai khi đang có một phiên chạy;
  - chặn khi hết `max_seconds`;
  - đếm số giây từ khung hình trả về đầu tiên;
  - từ chối token sai và key sai;
  - nhả khóa sau khi model bị lỗi.
- ai_service:
  - `SelfhostRealtimeProvider` chạy với một HTTP server giả: tạo phiên, 409 thành `REALTIME_PROVIDER_ERROR`,
    gọi kết thúc nhiều lần không lỗi, `used_seconds`;
  - công tắc trong composition;
  - các test WC-01 đến WC-08 hiện có, chạy với provider mới.
- web: `connectSelfhost` với WebSocket giả. Kiểm tra gửi khung hình đi, nhận khung hình về, tick ở khung hình
  đầu tiên, `onEnded` khi server đóng kết nối, và `stop`.
- Không test nào tải model thật. Các phép đo GPU là script, không phải test.

## 6. Điểm còn mở

1. Docker Desktop trên máy này có chuyển được card 4060 vào container hay không (bước 1 của giai đoạn 0).
2. FASHN VTON v1.5 sinh một keyframe trên 4060 mất bao lâu (bước 2 của giai đoạn 0). Kết quả này quyết định
   phương án A.
3. Giấy phép của bản WearAct FP8. Trọng số chính thức chỉ dùng được cho đồ án.
4. Khi demo trên máy này, cần đóng các chương trình đang dùng GPU (tab Chrome đang phát video, Discord,
   Steam) để giải phóng VRAM.
