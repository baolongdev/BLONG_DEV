# Kiến trúc Xiaozhi và vòng đời profile

> Cập nhật 2026-12-08 · AI-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E08 lịch sử

**English technical abstract.** The dashboard acts as a Xiaozhi client. Per-profile provisioning, verification and WebSocket sessions connect local audio paths to a remote conversation server.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Xiaozhi cung cấp hội thoại giữa người dùng và G1. Client dashboard quản lý profile, phiên xác thực, audio và MCP. Server cung cấp STT, LLM và TTS theo cấu hình bên vận hành.

## 2. Cơ sở lý thuyết

Thiết lập thiết bị qua OTA/provision lấy endpoint và các thuộc tính phiên. Bước kích hoạt gắn định danh với upstream. WebSocket mang frame điều khiển và audio trong phiên đã xác nhận.

## 3. Kiến trúc và luồng dữ liệu

Operator → API one-click → profile/OTA/activation/verifier → ConnectionManager → Xiaozhi server. Audio đến từ browser hoặc robot. MCP quay về registry backend khi feature bật.

## 4. Hiện thực trong mã nguồn

`one_click.connect` điều phối tạo profile, provision, activation/verify và connection. `ConnectionManager.connect/_run` theo dõi trạng thái, reconnect và media. `storage._fernet` dùng bí mật backend để mã hóa token.

## 5. Giao diện và hợp đồng dữ liệu

| Endpoint | Role |
| --- | --- |
| `POST /api/xiaozhi/connect` | Flow một nút |
| `GET /api/xiaozhi/profiles` | Metadata profile theo API |
| Client/server `hello` | Xác nhận transport và tham số audio |
| `/api/xiaozhi/profiles/{profile_id}/audio/stream` | Browser gateway |

## 6. Cấu hình

| Parameter | Nguồn | Ý nghĩa |
| --- | --- | --- |
| G1_XIAOZHI_DB | Default SQLite theo storage | Lưu cục bộ, cấp backup theo quyền |
| G1_XIAOZHI_SECRET_KEY | `<XIAOZHI_STORAGE_SECRET>` | Giải/mã token tài khoản |
| Upstream model/providers | CONFIGURATION NOT VERIFIED | Nằm ở server đã provision |

## 7. Cài đặt và thực thi

Dùng profile sandbox, biến môi trường backend và quy trình activation được duyệt. Không dùng profile thật phục vụ nghiên cứu ngoài điều kiện cho phép. Xem deployment guide.

## 8. Luồng vận hành

Chọn profile → provision và xác nhận activation → verify hello → READY → mở audio theo mode → nhận event STT/LLM/TTS → kết thúc hoặc reconnect có kiểm soát.

## 9. Kiểm thử và kiểm chứng

E08 ghi phiên bản trước trong browser/MCP. Mã hiện tại có robot gateway. Đường voice live và cấu hình server 08/12 chưa kiểm chứng.

## 10. Xử lý sự cố

| Hiện tượng | Khoanh vùng | Hướng xử lý |
| --- | --- | --- |
| Không READY | OTA, activation, schema hello hoặc codec | Đọc kết quả verify từng bước |
| Profile mất quyền | ID/token/storage key | Khôi phục theo kênh quản trị |

## 11. Hạn chế và phát triển

Phiên bản server, provider, policy lưu transcript và cửa sổ context chưa có code/manifest trong repo. Cần một phiên kiểm tra được phê duyệt.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Hệ hội thoại ánh xạ cấu hình thiết bị thành một phiên WebSocket có kiểm soát. Tầng client xử lý cảm nhận và phát audio cùng kiểm soát quyền tool. Chất lượng STT/LLM/TTS và cấu hình upstream phải xác minh ở server phụ trách.

## Vòng đời profile và bảo toàn cấu hình

`one_click.connect` chọn/lập profile, điều phối provision/activation/verify và chỉ nối media cho trạng thái sẵn. `verification.verify` trả từng bước thay vì một boolean duy nhất. `storage.save_profile` giữ settings định danh, token được mã hóa và đường `update_provisioning` cập nhật metadata của profile. `storage.update_mcp` clamp timeout theo phạm vi 250–10.000 ms trong source, còn giới hạn thực từng handler phải đối chiếu dispatcher/tool. Tránh coi setting UI là giới hạn duy nhất của server.

| Lớp | Sở hữu | Gỡ lỗi không lộ credential |
| --- | --- | --- |
| OTA và activation | Provisioning profile + upstream | Ghi trạng thái bước, lỗi đã redact và ID phiên được phép |
| Local persistence | SQLite, Fernet và secret do quản trị giữ | Xác nhận keystore/DB cùng môi trường, không serialize plaintext |
| Conversation | Upstream theo profile và ConnectionManager session | Kiểm hello, rate/output mode và READY |
| MCP policy | Profile allowlist và embedded registry | Kiểm tool visibility/spec/timeout của đúng session |

[One click](../../web_dashboard/backend/xiaozhi/one_click.py#L28) · [Verifier](../../web_dashboard/backend/xiaozhi/verification.py#L14) · [Storage](../../web_dashboard/backend/xiaozhi/storage.py#L210).

## 13. Tham chiếu và truy xuất

- [`web_dashboard/backend/xiaozhi/one_click.py`](../../web_dashboard/backend/xiaozhi/one_click.py)
- [`web_dashboard/backend/xiaozhi/connection_manager.py`](../../web_dashboard/backend/xiaozhi/connection_manager.py)
- [`web_dashboard/backend/xiaozhi/verification.py`](../../web_dashboard/backend/xiaozhi/verification.py)
- [`web_dashboard/backend/xiaozhi/storage.py`](../../web_dashboard/backend/xiaozhi/storage.py)
- [`web_dashboard/backend/api/xiaozhi_api.py`](../../web_dashboard/backend/api/xiaozhi_api.py)
- [`web_dashboard/XIAOZHI_PHASE5.md`](../../web_dashboard/XIAOZHI_PHASE5.md)
