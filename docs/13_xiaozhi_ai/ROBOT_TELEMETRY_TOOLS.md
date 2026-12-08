# Chín công cụ MCP, schema và nguồn dữ liệu

> Cập nhật 2026-12-08 · AI-04/TOOLS · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · static review

**English technical abstract.** Individual tool handlers expose bounded telemetry and local fact retrieval with explicit availability semantics.

Các tên đầy đủ được dùng trong registry. Input rỗng nghĩa object `{}`. Dispatcher nhận `arguments` dạng object và kiểm hợp đồng đã khai báo ở các đường code tương ứng. Kết quả telemetry dùng envelope `available, source, measured_at, age_ms, stale, data`, có thể kèm `reason`. `measured_at` theo timestamp adapter. Thiếu mốc thì `age_ms` rỗng. Hai trường robot mode/safety có thể là null theo handler hiện tại.

| Tool | Handler/input | Data/output và nguồn |
| --- | --- | --- |
| `self.g1.get_robot_status` | `robot_status`, {} | LowState connected, RPY, odometry. Unavailable khi mất LowState |
| `self.g1.get_battery_status` | `battery_status`, {} | SOC/SOH, voltage/current, nhiệt độ và trạng thái cells nếu BMS cấp |
| `self.g1.get_joint_states` | `joint_states`, `group` tùy chọn, mặc định `all` | LowState position rad, velocity rad/s, torque Nm, tối đa 29 joint. Groups `all/legs/waist/arms/left_arm/right_arm`. Group sai → invalid params |
| `self.g1.get_camera_status` | `camera_status`, {} | Trạng thái RGB/depth, resolution và lỗi adapter. Không lấy ảnh |
| `self.g1.get_connectivity_status` | `connectivity_status`, {} | LowState connected và odometry. Availability envelope có thể true khi robot disconnected |
| `self.g1.get_system_health` | `system_health`, {} | Snapshot CPU, memory và health host. Unavailable khi chưa có mẫu |
| `self.g1.get_active_alerts` | `active_alerts`, {} | Telemetry unavailable và battery low nếu SOC dưới 20. Không bao phủ toàn bộ cảnh báo firmware |
| `self.g1.get_capabilities` | `capabilities`, {} | `read_only`, `control_tools`, `image_upload` và danh sách registry |
| `self.heineken.search_knowledge` | `heineken_search`, query 1–500 ký tự, market VN, top_k 1–5 | `available/reason/answer_guidance/results`. Item chứa `title/text/requires_review` |

Tám handler đầu đọc snapshot. Handler cuối lookup Markdown. Static review không thấy publish lệnh motor, chỉnh config hay chụp ảnh trong các handler. Sau kiểm session và allowlist, Dispatcher trả lỗi method/tool không hợp lệ, `-32001` khi timeout và `-32002` khi adapter unavailable do exception. Trường hợp handler trả `available=false` vẫn có thể là JSON-RPC thành công về protocol. Dùng E07 và E08 để phân biệt test với phiên live.

[Nguồn registry](../../web_dashboard/backend/xiaozhi/mcp/registry.py) · [Dispatcher](../../web_dashboard/backend/xiaozhi/mcp/dispatcher.py) · [Tích hợp](MCP_INTEGRATION.md).
