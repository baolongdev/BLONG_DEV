# Khởi động theo phụ thuộc và readiness

> Cập nhật 2026-12-08 · OPS-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

Trong môi trường đã được người phụ trách cho phép, đối chiếu path và biến từng unit với [deployment architecture](../03_environment_deployment/DEPLOYMENT_ARCHITECTURE.md). Thứ tự có network/overlay → RealSense publisher → FoundationPose worker. Nav controller cần network, DDS/ROS và localization/TF. ROS alignment chờ Nav và FoundationPose và dùng dry-run theo wrapper checkout. Backend/UI và Xiaozhi dùng readiness riêng của từng nguồn.

Kiểm tra không tác động bằng `systemctl is-active realsense-rgbd.service foundationpose.service g1-nav-controller.service`, rồi đọc stamp/status ở giao diện được cấp quyền. Giá trị active chỉ xác nhận process. `run_g1_nav_controller.sh` khởi động launch có thể bật motion. Chạy theo quy trình giám sát hardware. Kiểm trạng thái nguồn lệnh, map/TF và stop latch trước mỗi bản demo. [Lệnh có thật trong wrapper](../../unitreeg1_ws/scripts/run_g1_nav_controller.sh).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Người phụ trách triển khai cùng operator. Dùng profile và quyền được người phụ trách chỉ định.

Xác nhận staged manifest, camera owner, map đúng phiên và thiết bị ở vùng thử. Chốt readiness từ host đến stream và consumer rồi mới xem trạng thái motion. Mỗi start chỉ theo quyền cấp riêng.

Nếu unit active nhưng không frame, xác định stamp/demand. Nếu pose valid nhưng Nav unconfigured, giữ riêng hai readiness. Không dùng service start/launch thử để chẩn đoán trước khi profile được duyệt.

[Tài liệu liên quan](DIAGNOSTIC_PLAYBOOKS.md).
