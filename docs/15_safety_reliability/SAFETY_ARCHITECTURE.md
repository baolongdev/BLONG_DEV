# Quyền thao tác, an toàn phần mềm và giới hạn thực tế

> Cập nhật 2026-12-08 · SAFE-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E07 static/test evidence

**English technical abstract.** Operator authorization, motion ownership, ROS watchdogs and goal latching guard independent boundaries. Physical stopping performance and certification remain outside the verified scope.

| Tầng | Kiểm tra và giới hạn | Điểm nguồn |
| --- | --- | --- |
| Operator | Session, origin, CSRF, robot token và WS ticket theo route. Khoá theo phiên vận hành | [security.py](../../web_dashboard/backend/security.py), [operator_lock.py](../../web_dashboard/backend/drivers/operator_lock.py) |
| Road to motion | Nav2, alignment và nguồn vận tốc khác có điều kiện owner, goal/stop latch | [managed_motion.py](../../web_dashboard/backend/drivers/managed_motion.py), [mux](../../unitreeg1_ws/src/g1_nav_safety/src/velocity_mux_node.cpp) |
| Guard | Độ mới command, health components, mux state và giới hạn vận tốc. Collision Monitor theo profile launch | [guard](../../unitreeg1_ws/src/g1_nav_safety/src/velocity_guard_node.cpp), [safety.yaml](../../unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml) |
| Robot bridge | Kiểm FSM và ownership. Watchdog 0,25 s. Firmware lease lệnh Move theo duration 1 s trong YAML | [robot interface](../../unitreeg1_ws/src/g1_nav_bringup/config/robot_interface.yaml) |
| Phần cứng | Vùng an toàn, nguồn, cơ cấu dừng độc lập, thermal và tải cần kiểm cơ khí | [giới hạn](../18_limitations_future_work/TECHNICAL_LIMITATIONS.md) |

Trình tự chẩn đoán sự cố: ghi thời gian, trạng thái goal, nguồn lệnh và timestamp của các health báo lỗi. Khi link hoặc feedback mất, dùng quy trình dừng đã được người phụ trách chứng nhận tại chỗ. Kiểm tra sự hồi phục khi robot đang ở trạng thái được giám sát. Không đặt lại latch, bật output, đổi timeout hay giảm protection để xác minh nhanh.

Từ sai số stale có thể suy lỗi dữ liệu, QoS, clock hoặc supervisor theo lớp, không quy trực tiếp thành lỗi motor. Dữ liệu E07 xác nhận sự hiện diện của test. Thử nghiệm stop latency ở phần cứng trong tải, mất network, mất process, va chạm và tình huống pin/nhiệt còn REQUIRES HARDWARE VALIDATION. Không dùng thời gian watchdog làm thông số dừng vật lý.

## Failure propagation và điều kiện bàn giao

| Fault | Các lớp còn hiệu lực | Việc phải xác nhận |
| --- | --- | --- |
| UI/tab đóng hoặc auth hết hạn | HTTP/WS auth và operator lock. Driver/bridge có trạng thái riêng | Consumer không có phiên mới. Goal, worker và trạng thái robot hiện tại vẫn phải kiểm |
| Nav goal terminal hoặc cancel | Mux theo action status và source timeout, guard kiểm nguồn và freshness | Xem terminal goal, output Twist và điểm dừng cơ khí tách riêng |
| Mất cloud/odom/TF | Adapter health, mux readiness và guard ledger theo source | Đo age đầu vào, fault reason, tránh chẩn đoán chỉ qua UI stale |
| Mất bridge/RPC reply | Timeout theo cầu và expiry cấu hình firmware | Watchdog không chứng minh stop distance; cần test được phê duyệt |
| Đang giữ thùng, lỗi tool/network | Ack vacuum/hand và action policy chỉ báo state phần mềm | Giữ tải được đỡ, xác nhận retention vật lý và quy trình release |

Chỉ thử fault adapter/UI/RPC trên fixture khi hệ đang vận hành sản xuất nghiên cứu. Hardware evidence cần owner xác định risk và điều kiện dừng, operator thực hiện theo approved procedure. [Failure database](../16_testing_validation/FAILURE_CASE_DATABASE.md) · [Các lớp state](../01_system_architecture/END_TO_END_WORKFLOWS.md).
