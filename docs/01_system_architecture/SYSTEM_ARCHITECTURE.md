# Ranh giới kiến trúc và quyền sở hữu

> Cập nhật 2026-12-08 · SYS-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED

**English technical abstract.** Robot firmware, ROS navigation, perception workers, dashboard drivers and the conversation server form separate data and control domains.

| Domain | Đầu vào và đầu ra | Quyền sở hữu |
| --- | --- | --- |
| Robot và thiết bị | LowState, BMS, odom, LiDAR. Sport RPC, arm/hand, audio | Firmware/SDK vendor, cơ cấu hút và gateway tích hợp do nhóm quản lý |
| ROS 2 Humble | Map/TF, costmap, planner/controller/actions. Twist đã guard | Nav2 upstream và package ROS workspace do nhóm tích hợp |
| Perception | Aligned RGB-D, K, mesh, detector. Pose/status dùng DDS | Upstream FoundationPose/YOLOE và supervisor/adapter nhóm |
| HMI | Browser panel, Rest/WS, runner và operator session | Next.js/FastAPI và code tích hợp của nhóm |
| Voice | OTA/activation, Opus, STT/LLM/TTS, MCP JSON-RPC | Client/registry do nhóm tích hợp. Model/server ngoài phạm vi checkout |

Đường quan sát vận chuyển telemetry, snapshot và ảnh. Đường lệnh có quyền theo phiên, ownership và trạng thái fail gate. Timestamps và frame phải được giữ qua biên. Tách transport được triển khai (DDS/HTTP/WS) khỏi graph startup thực tế (E01 chỉ thấy process/service đang chạy). [Sơ đồ](../assets/diagrams/README.md) · [Inventory](../inventory/MODULE_INVENTORY.md).
