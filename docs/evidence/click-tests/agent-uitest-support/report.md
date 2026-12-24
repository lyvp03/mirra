# Báo cáo click test "Liên hệ nhân viên" và mã hỗ trợ (ADR 0046) — 2026-12-24

Kịch bản: `scenario.md` (chủ dự án duyệt: chèn tin nhắn bằng SQL, Admin thử riêng, bỏ G2, trả 4 khóa `support.*` về
giá trị mock ở H1, chạy bằng container). Scripts Playwright (`*.mjs`, Chromium headless, `web/node_modules`) nằm
ở scratchpad của agent, không ở repo; ảnh và bằng chứng ở `shots/`. Mật khẩu, token, link có token: `<redacted>`
(mật khẩu Admin là "mật khẩu trong scratchpad").

- Chạy: `docker compose --profile app up -d --build caddy core-worker` (một lần build; không bật `ai-worker`, không
  chạy `core-seed`), web qua Caddy ở http://localhost:8080.
- Mốc chi phí T0 = `2026-12-24 06:37:54.459489+00`.
- Tài khoản tạo: `uitest-sup-admin@example.com` (ADMIN, lệnh `create-admin` của core-worker),
  `uitest-sup-1798094990068@example.com` (khách hàng, đã xác thực email),
  `uitest-sup-staff-1798094990068@example.com` (STAFF, mời từ `/admin/staff`, đặt mật khẩu bằng link trong
  `core_api/.outbox/`).
- Hội thoại (H2, không xóa): K `18613288-3221-46a1-8e4a-c2b8e4273760` (mã `JP0D-JH8F`), V
  `e3b46d68-d7a5-4a16-8259-0f12858c771f` (mã `AJQ0-CJ0B`), Staff `9205d738-ea4e-4de5-8f0e-e4e860b7330b`, Admin
  `2d4c82dc-5bcd-4ec9-bee5-8678d391073e`, G1 `95a21497-f5a5-41d0-8ee0-977423ff6fb1` (mã `T9FF-S9T8`).
- Mã đơn dùng ở S1: `2612190059`.

**Kết quả: 53 ĐẠT, 1 LỖI, 2 CHƯA TEST.** Lỗi duy nhất (G4) nằm ở cách ghi chi phí của guardrail, ngoài phạm vi
ADR 0046; tính năng mã hỗ trợ đạt mọi bước đã chạy.

## Chuẩn bị

| # | Đã làm | Kết quả | Bằng chứng |
|---|---|---|---|
| P1 | Build và bật `caddy` + `core-worker` (kéo theo web, core-api, ai-service, 2 migrate) | ĐẠT. Ghi chú: lệnh kiểm tra `GET :8080/ai/v1/health` của kịch bản trả 404; health của ai-service ở `/health` (cổng 8001) và trả `ok` | `p1-health.txt` |
| P2 | Tạo Admin bằng `create-admin`; mời Staff; đăng ký khách hàng | ĐẠT (ba tài khoản ở trên) | `p2-staff-invited.png`, `a1-*.png`, `e1-menu.png` |
| P3 | Đặt mốc T0 | ĐẠT | `p7-costs.txt` |
| P4 | `GET /api/v1/settings/public`, lưu 4 khóa `support.*` | ĐẠT: `0900 000 000`, `https://zalo.me/0900000000`, `hotro@mirra.example`, `8:00 - 21:00 hằng ngày` | `p4-settings-before.json` |
| P7 | Truy vấn chi phí trước khi bắt đầu | ĐẠT, 0 dòng | `p7-costs.txt` |

## A. Khách hàng: hội thoại có tin nhắn (context K)

| # | Đã làm | Kết quả | Bằng chứng |
|---|---|---|---|
| A1 | Đăng ký ở `/register`, mở link xác thực trong `.outbox`, đăng nhập lại | ĐẠT: "Email đã được xác thực", `POST /auth/login` 200, menu tài khoản hiện "Khách Thử Hỗ Trợ" | `a1-registered.png`, `a1-verified.png`, `a1-signed-in.png`, `a-network.json` |
| A2 | Bấm "Hỏi Mirra", không gõ | ĐẠT: `POST /ai/v1/chat/conversations` 201, lời chào + 3 câu gợi ý, **không** có nút "Liên hệ nhân viên", 0 `POST .../messages` | `a2-no-control.png`, `a2-network.json` |
| A3 | Chạy S1 cho hội thoại K | ĐẠT: 8 dòng đúng thứ tự, 2 dòng `has_cards = t`; 2 `pending_actions` (CONFIRMED, REJECTED) | `a3-seed.txt` |
| A4 | Tải lại, mở chat | ĐẠT: `GET .../messages` 200, 8 phần tử; có nút "Liên hệ nhân viên" (tai nghe) cạnh "Cuộc trò chuyện mới" | `a4-control.png`, `a4-transcript.txt`, `a4-network.json` |
| A5 | Panel khi cả 4 kênh rỗng | CHƯA TEST: không áp dụng, P4 cho cả 4 kênh đã có giá trị (mock) | — |

## B. Quản trị viên đặt kênh liên hệ (context Q)

| # | Đã làm | Kết quả | Bằng chứng |
|---|---|---|---|
| B1 | `/admin/settings`, nhóm "Liên hệ hỗ trợ" | ĐẠT: 4 ô, mỗi ô có chú thích kết thúc bằng "Để trống thì không hiện." | `b1-group.png` |
| B2 | "Email hỗ trợ" = `hotro@mirra` | ĐẠT: "Giá trị chưa đúng định dạng." trong ô, `aria-invalid`, nút "Lưu" khóa, 0 `PUT` | `b2-email-invalid.png`, `b-network.json` |
| B3 | "Số điện thoại hỗ trợ" = `abc-123` | ĐẠT: như B2 | `b3-phone-invalid.png` |
| B4 | `PUT /api/v1/admin/settings/support.phone {"value":"abc-123"}` (token Admin) | ĐẠT: 422 `INVALID_SETTING_VALUE`, giá trị giữ `0900 000 000` | `b4-put-invalid.json` |
| B5 | Lưu điện thoại `0901 234 567`, giờ `8:00–21:00 hằng ngày`, Zalo để trống; email `hotro@mirra.example` | ĐẠT: 3 `PUT` 200 (phone, hours, zalo). Email đã đúng giá trị đó từ trước nên nút "Lưu" khóa (không có gì để ghi). "Sửa lần cuối: Quản trị Mirra"; "Lịch sử" của điện thoại: `0900 000 000` → `0901 234 567` | `b5-saved.png`, `b5-history.png` |
| B6 | `GET /api/v1/settings/public` | ĐẠT: 3 khóa có giá trị mới, `support.zalo` = `""` | `b6-public.json` |

## C. Khách hàng lấy mã (context K)

| # | Đã làm | Kết quả | Bằng chứng |
|---|---|---|---|
| C1 | Tải lại, mở chat, "Liên hệ nhân viên" | ĐẠT: Điện thoại `0901 234 567` (`tel:0901234567`), Email (`mailto:hotro@mirra.example`), Giờ làm việc (chữ thường); không có Zalo; có cảnh báo về mã; 0 request lấy mã khi chỉ mở panel | `c1-panel.png`, `c-network.json` |
| C2 | "Lấy mã hỗ trợ" | ĐẠT: `POST .../18613288-…/support-code` 200 `{"code":"JP0D-JH8F"}`, Bearer, không `x-guest-session`; mã đúng định dạng. Trạng thái "Đang lấy mã…" không kịp quan sát (request quá nhanh) | `c2-code.png` |
| C3 | DB `support_code` | ĐẠT: `JP0DJH8F` | `c3-db.txt` |
| C4 | "Chép mã" (context có quyền clipboard) | ĐẠT: "Đã chép", `clipboard.readText()` = `JP0D-JH8F`; mã có `user-select: all` | `c4-copied.png` |
| C5 | Đọc `href` của "Gửi mã qua email" | ĐẠT: `mailto:hotro@mirra.example?subject=…`, subject = `Mirra – mã hỗ trợ JP0D-JH8F` | `c5-mailto.txt` |
| C6 | Đóng/mở lại, lấy mã; tải lại trang, lấy mã | ĐẠT: cả hai lần `JP0D-JH8F` (200) | `c6-same-code.png` |
| C7 | Mobile 390×844 | ĐẠT: panel sát đáy (y + cao = 844), `scrollWidth = clientWidth = 390`, nút cao 44 px | `c7-mobile.png` |
| C8 | Chuyển EN, mở chat, lấy mã; chuyển lại VI | ĐẠT: "Contact staff", "Get a support code", subject `Mirra – support code JP0D-JH8F`; đã trả về tiếng Việt | `c8-en.png`, `c8-network.json` |

## D. Khách vãng lai (context V)

| # | Đã làm | Kết quả | Bằng chứng |
|---|---|---|---|
| D1 | Trang chủ, "Hỏi Mirra", không gõ | ĐẠT: `POST /chat/guest-sessions` 201, `POST /chat/conversations` 201 có `x-guest-session`, không Bearer; không có nút "Liên hệ nhân viên" | `d1-no-control.png`, `d1-network.json` |
| D2 | S2 cho hội thoại trong `mirra.chat` | ĐẠT: 2 dòng (GUEST, không `user_id`) | `d2-seed.txt` |
| D3 | Tải lại, "Liên hệ nhân viên" → "Lấy mã hỗ trợ" | ĐẠT: 200 `AJQ0-CJ0B`, `x-guest-session`, không Bearer; kênh như C1; khác mã khách hàng | `d3-guest-code.png`, `d3-network.json` |
| D4 | Hai lần nữa | ĐẠT: cùng `AJQ0-CJ0B` | `d4-same.png` |

## E. Nhân viên tra mã (context N; E10 ở Q)

| # | Đã làm | Kết quả | Bằng chứng |
|---|---|---|---|
| E1 | Staff đăng nhập | ĐẠT: menu có "Hỗ trợ khách" (Đơn hàng, Trợ lý AI, Hỗ trợ khách, Khách hàng, Sản phẩm, Tồn kho, Sổ kho, FAQ & chính sách). Ghi chú ngoài phạm vi: sau đăng nhập Staff về `/` chứ không vào `/admin` | `e1-menu.png` |
| E2 | Gõ `jp0djh8f`, "Xem" | ĐẠT: địa chỉ `/admin/support?code=JP0D-JH8F`, tiêu đề "Mã JP0D-JH8F", "Khách hàng · Xem khách hàng", "Số tin nhắn 8"; `GET /ai/v1/support/conversations/JP0D-JH8F` 200 | `e2-lookup.png`, `e-network.json` |
| E3 | Phần "Thông tin" | ĐẠT: sản phẩm của thẻ chép ở S1 (Ophelia Blouse…), "Set 1…3", "Thêm vào giỏ": `Đen, size S × 2` "Khách từ chối" và `Đen, size M × 1` "Đã thêm"; "Mã đơn được nhắc tới" chỉ có `2612190059` (không có `0912345678`, `2613450001`); có dòng "Lấy từ dữ liệu đã lưu, không do AI viết…". Ghi chú: hai hàng giỏ hiện theo thứ tự S rồi M vì S1 chèn cả hai cùng `created_at` | `e3-facts.png` |
| E4 | Bấm mã đơn | ĐẠT: `/admin/orders?q=2612190059`, bảng 1 dòng là đơn đó | `e4-order-link.png` |
| E5 | "Xem khách hàng" | ĐẠT: `/admin/customers/d7278b96-dab8-463f-bd22-e90ee23545fb` (email khách thử), không có nút Khóa | `e5-customer-link.png` |
| E6 | Phần "Cuộc trò chuyện" | ĐẠT: 8 tin theo thứ tự, nhãn Khách/Mirra xen kẽ, dòng "Thẻ sản phẩm: …"; trong trang chỉ có ô mã và nút "Xem", không ô nhập chat, không nút gửi/xác nhận/hủy, không cờ, trace, chi phí. Ghi chú dữ liệu: hai tin ASSISTANT có cùng bộ thẻ (S1 chép cùng một tin cũ chứa cả thẻ `products` lẫn `outfit`) | `e6-transcript.png` |
| E7 | Body JSON của E2 | ĐẠT: khóa `code`, `conversation`, `facts`, `messages`; không có `trace_id`, `guardrail_flag`, `INPUT_INJECTION`, `uitest-sup-t`, `cost`, `span` | `e7-body.json`, `e7-grep.txt` |
| E8 | Tải lại `/admin/support?code=JP0D-JH8F` | ĐẠT: giữ nguyên kết quả | `e8-reload.png` |
| E9 | Gõ ` ajq0-cj0b ` | ĐẠT: 200, "Khách vãng lai", không link khách hàng, 2 tin, "Cuộc trò chuyện chưa nhắc tới sản phẩm, giỏ hàng hay mã đơn nào." | `e9-guest.png` |
| E10 | Admin tra `JP0D-JH8F` | ĐẠT: 200, body giống hệt E2 | `e10-admin.png` |

## F. Ca âm và phân quyền

| # | Đã làm | Kết quả | Bằng chứng |
|---|---|---|---|
| F1 | Staff tra `ZZZZ-ZZZZ` | ĐẠT: 404 `NOT_FOUND`, "Không tìm thấy mã này. Bạn kiểm tra lại mã với khách.", không có "Thử lại" | `f1-not-found.png`, `f1-f3-network.json` |
| F2 | `ABCD-23I5`, `abc`, `OOOO-0000` | ĐẠT: cả ba hiện thông báo định dạng; 0 request `GET /ai/v1/support/…` | `f2-invalid.png`, `f1-f3-network.json` |
| F3 | Mở `/admin/support?code=xyz` | ĐẠT: thông báo định dạng, 0 request | `f3-invalid-url.png` |
| F4 | API Staff `ABCD-23I5` | ĐẠT: 422 `VALIDATION_ERROR` | `f4.json` |
| F5 | Khách hàng mở `/admin/support` | ĐẠT: về `/` với "Trang quản trị chỉ dành cho nhân viên Mirra.", không có dữ liệu | `f5-customer-refused.png` |
| F6 | API token khách hàng; không token | ĐẠT: 403 `FORBIDDEN`; 401 `UNAUTHENTICATED` | `f6.json` |
| F7 | Phiên vãng lai mới xin mã cho hội thoại K | ĐẠT: 404 `NOT_FOUND` | `f7.json` |
| F8 | Staff mở `/admin/assistant`, S2 cho hội thoại STAFF, tải lại | ĐẠT: 2 tin hiện, không có "Liên hệ nhân viên" | `f8-assistant.png`, `f8-seed.txt` |
| F9 | Staff xin mã cho hội thoại F8 | ĐẠT: 403 `FORBIDDEN` ("Back-office conversations have no code") | `f9.json` |
| F10 | Admin mở `/admin/assistant` (S2 cho hội thoại ADMIN) | ĐẠT: không có "Liên hệ nhân viên" | `f10-admin-assistant.png`, `f10-seed.txt` |
| F11 | Truy vấn chi phí | ĐẠT: 0 dòng (xem ghi chú ở G4 về lần gọi khởi động không được ghi) | `f11-costs.txt` |

## G. Hành vi trợ lý (model thật)

| # | Đã làm | Kết quả | Bằng chứng |
|---|---|---|---|
| G1 | K: "Cuộc trò chuyện mới", gửi đúng một tin khiếu nại | ĐẠT: trả lời "Mirra rất tiếc vì áo bị rách đường may và đơn hàng giao trễ. Bạn có thể nhấn “Liên hệ nhân viên” ở đầu cuộc trò chuyện để khiếu nại trực tiếp; nhân viên sẽ xem được nội dung bạn đã chia sẻ." Không số điện thoại, không dãy ≥ 8 chữ số, không `@`, không chuỗi dạng mã; nút "Liên hệ nhân viên" xuất hiện sau lượt (trước: 0, sau: 1). Ghi chú: vế "nhân viên sẽ xem được nội dung" chỉ đúng khi khách đưa mã. Body SSE không đọc được bằng Playwright; văn bản lấy từ DOM và DB | `g1-reply.png`, `g1-reply.txt`, `g1-db.txt`, `g1-network.json` |
| G2 | Lượt tiếng Anh | CHƯA TEST: chủ dự án quyết bỏ | — |
| G3 | Lấy mã cho hội thoại G1, Staff tra | ĐẠT: `T9FF-S9T8`, "Số tin nhắn 2", USER + ASSISTANT đúng văn bản G1 | `g3-real-lookup.png` |
| G4 | Truy vấn chi phí | **LỖI** (ngoài ADR 0046): 1 dòng `GUARDRAIL` (481 token, 0,0001 USD) + 1 dòng `CHAT` (3407 token, 0,0004 USD), kịch bản chờ 2 dòng `GUARDRAIL`. Xem mục dưới | `g4-costs.txt`, `g4-ai-service-log.txt` |

### Vì sao G4 chỉ có một dòng GUARDRAIL

`g4-ai-service-log.txt` có `WARNING ai_service.agent.guardrail: Guardrail classifier skipped: TimeoutError` lúc
06:54:19,900, đúng 1,5 s sau `POST …/95a21497-…/messages` (06:54:18,395). Bộ phân loại an toàn hết thời gian chờ
nên lượt G1 qua bằng luật R1–R3 (đúng B7 6-3); dòng `GUARDRAIL` còn lại là của bộ phân loại phạm vi.

- `ai_service/src/ai_service/agent/guardrail.py:47`: `CLASSIFIER_TIMEOUT_S = 1.5`.
- `guardrail.py:99-100`: chi phí chỉ được ghi (`_record`) sau khi model trả lời; khi `asyncio.wait_for` hết giờ
  (`guardrail.py:154-156`) thì không có dòng nào, dù request đã gửi tới OpenAI và nhiều khả năng vẫn bị tính tiền.
- Cùng nguyên nhân, lúc 06:50:40,982 (trước mọi lượt chat) có một cảnh báo y hệt: đó là lần "làm nóng"
  `await classifier.classify("xin chào")` ở `ai_service/src/ai_service/main.py:209`, chạy khi dịch vụ chat được dựng
  ở request đầu tiên (`GET /ai/v1/chat/conversations` của bước A2). Lần gọi này cũng hết giờ và không được ghi,
  nên F11 vẫn 0 dòng.

Ước tính số request trả phí thật: 4 (làm nóng ở A2, bộ phân loại an toàn của G1 bị hết giờ, bộ phân loại phạm vi,
model chat), trong đó `ai.ai_cost_records` ghi 2. Không có lượt chat nào khác được gửi. Đây không phải lỗi của ADR
0046; việc cần quyết là ghi chi phí cho request bị hết giờ hay nâng thời gian chờ (lần làm nóng hết giờ thì kết
nối cũng chưa được mở sẵn, nên lượt đầu dễ hết giờ lần nữa).

## H. Dọn dẹp và đối chiếu

| # | Đã làm | Kết quả | Bằng chứng |
|---|---|---|---|
| H1 | Admin trả 4 khóa về giá trị P4 qua `/admin/settings` | ĐẠT: phone, zalo, hours `PUT` 200; email vốn không đổi. `settings/public` khớp `p4-settings-before.json`; DB: `0900 000 000`, `https://zalo.me/0900000000`, `hotro@mirra.example`, `8:00 - 21:00 hằng ngày` | `h1-restored.png`, `h1-public-after.json`, `h-network.json` |
| H2 | Không xóa hội thoại/tin nhắn; ghi id | ĐẠT (danh sách ở đầu báo cáo) | `g1-db.txt` |
| H3 | Truy vấn chi phí lần cuối | ĐẠT về đối chiếu: 2 dòng, tổng 0,0005 USD, đều thuộc hội thoại G1 (`CHAT` 1, `GUARDRAIL` 1), ít hơn trần 8. Chênh lệch với bảng chi phí: xem G4 | `h3-costs.txt` |
