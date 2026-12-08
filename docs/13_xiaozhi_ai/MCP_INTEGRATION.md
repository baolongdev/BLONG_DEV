# MCP, phiên, giới hạn tool và dữ liệu trả về

> Cập nhật 2026-12-08 · AI-04 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E07/E08

**English technical abstract.** The embedded MCP endpoint routes JSON-RPC to a bounded local registry. Current handlers read snapshots or retrieve local knowledge.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

MCP cho Xiaozhi truy vấn trạng thái và kho tri thức. Phạm vi thực tế theo registry và allowlist từng profile.

## 2. Cơ sở lý thuyết

JSON-RPC gắn id cho request/reply. Tool discovery cung cấp input schema và mô tả. Tool result dùng message text chứa JSON để model giải thích.

## 3. Kiến trúc và luồng dữ liệu

Server gửi MCP trong phiên Xiaozhi → ConnectionManager kiểm tra/dispatch → Dispatcher kiểm session/policy → registry handler đọc cache/lookup → JSON-RPC response.

## 4. Hiện thực trong mã nguồn

`Dispatcher.handle` kiểm JSON-RPC, session, method, allowlist và giới hạn input. Handler chạy qua wait_for. Nó kiểm payload media bị chặn, kích cỡ kết quả và ghi recent state. Xem bảng công cụ theo handler ở `ROBOT_TELEMETRY_TOOLS.md`.

## 5. Giao diện và hợp đồng dữ liệu

| Method | Kết quả |
| --- | --- |
| `initialize` | protocolVersion 2024-11-05 và capabilities |
| `tools/list` | Tên, mô tả, inputSchema, cursor |
| `tools/call` | JSON text content hoặc error, liên kết request ID |

## 6. Cấu hình

| Parameter | Giá trị/nguồn | Tác động |
| --- | --- | --- |
| Tool timeout | 2,0 s default Tool | `wait_for` của Dispatcher |
| Allowlist/policy | Profile API | Ràng buộc tool nhìn thấy/gọi được |
| Knowledge query | 1–500 ký tự | Không upload ảnh hay payload media |

## 7. Cài đặt và thực thi

Bật MCP trong profile được cấp quyền và chỉ chọn các tool cần cho mục đích demo. Kiểm local fixture trước triển khai. Chưa gọi server/tool live trong audit.

## 8. Luồng vận hành

READY → initialize → list → call → kiểm schema/session → thực thi snapshot read → trả envelope có freshness hoặc lỗi → mô hình dùng kết quả trong lượt.

## 9. Kiểm thử và kiểm chứng

E08 có phase MCP. Static review từng handler xác nhận đọc trạng thái hoặc lookup knowledge. Kết quả live từ upstream mới và mọi ràng buộc tài khoản chưa xác minh.

## 10. Xử lý sự cố

| Dấu hiệu | Xem dữ liệu | Hướng xử lý |
| --- | --- | --- |
| Session mismatch | Session id và connection hello | Làm mới phiên hợp lệ |
| Tool unavailable/timeout | Allowlist, age, timeout và adapter | Xác nhận nguồn telemetry |
| Kết quả quá rộng | Scope args và policy | Giới hạn field tại handler |

## 11. Hạn chế và phát triển

Đánh giá lại quyền khi bổ sung handler, nhất là bất kỳ thao tác đụng đến trạng thái robot. Không suy toàn bộ hệ thống read-only từ tên allowlist.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Giao tiếp MCP cung cấp hợp đồng truy xuất có phạm vi theo phiên và từng profile. Registry hiện tại bao gồm telemetry và tìm kiếm kho tri thức. Cơ chế availability và timeout giúp hạn chế suy diễn khi nguồn vắng hoặc cũ.

## Ranh giới dữ liệu giữa handler và câu trả lời

Trong phiên, ConnectionManager có giới hạn pending MCP tasks (`MCP_MAX_PENDING=16` trong source), tránh một đợt call làm cản audio. Dispatcher thực thi handler bằng luồng `to_thread` và timeout await. Đọc timeout như giới hạn chờ RPC. Việc coroutine hết thời gian không chứng minh công việc đồng bộ đã dừng ngay. Vì vậy review mọi handler mới trước khi thêm quyền và giữ transport result nhỏ.

Mỗi tool telemetry cần ghi available/stale/reason, source và measured_at ở output. Availability của envelope connectivity nói về khả năng trả snapshot và có thể đi kèm robot disconnected. Tool knowledge riêng trả nội dung đã lược metadata; kiểm fact provenance bằng corpus và revision. `requires_review` là dấu review nguồn chứ không bảo đảm LLM tôn trọng. Test đúng phiên và allowlist, expired snapshot, invalid args, timeout, output masking và case không có nguồn. [Dispatcher](../../web_dashboard/backend/xiaozhi/mcp/dispatcher.py#L34) · [JSON schema và handlers](ROBOT_TELEMETRY_TOOLS.md).

## 13. Tham chiếu và truy xuất

- [`web_dashboard/backend/xiaozhi/mcp/registry.py`](../../web_dashboard/backend/xiaozhi/mcp/registry.py)
- [`web_dashboard/backend/xiaozhi/mcp/dispatcher.py`](../../web_dashboard/backend/xiaozhi/mcp/dispatcher.py)
- [`web_dashboard/backend/xiaozhi/connection_manager.py`](../../web_dashboard/backend/xiaozhi/connection_manager.py)
- [`web_dashboard/backend/api/xiaozhi_api.py`](../../web_dashboard/backend/api/xiaozhi_api.py)
- [`web_dashboard/XIAOZHI_PHASE4.md`](../../web_dashboard/XIAOZHI_PHASE4.md)
