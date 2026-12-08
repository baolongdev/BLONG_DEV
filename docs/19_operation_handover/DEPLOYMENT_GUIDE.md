# Dựng lại môi trường tại máy mới

> Cập nhật 2026-12-08 · OPS-07 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

Xác nhận host target, firmware, ROS Humble/RMW, CUDA ABI và quyền mạng. Dựng ROS overlay theo khối `colcon build --symlink-install --packages-select ...` trong [README ROS](../../unitreeg1_ws/README.md), với danh sách package ở chính README. Backend dùng [requirements](../../web_dashboard/backend/requirements.txt). Entrypoint là `web_dashboard/backend/server.py`. Frontend chuẩn bị theo lockfile, `npm run build` lấy từ [package](../../web_dashboard/frontend/package.json).

Tách venv native/perception khỏi backend. Khôi phục asset theo [manifest](MODEL_AND_DATA_ASSETS.md), sau đó thiết lập origin, secret và interface theo template và người quản trị. Review service path và chỉ cấp quyền triển khai sau khi pass checks. Đánh dấu CONFIGURATION NOT VERIFIED đến khi có manifest máy đích. [Deployment architecture](../03_environment_deployment/DEPLOYMENT_ARCHITECTURE.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Maintainer chuẩn bị host staging. Dùng profile và quyền được người phụ trách chỉ định.

Tách toolchain robot và dashboard, giữ venv model riêng. Thu manifest hệ điều hành, ROS overlay, frontend lockfile, firmware, model hash và map trước staging. Xác minh installed paths và override.

Expected có log pin và readiness graph cho từng process. Dừng khi native ABI hoặc map/calibration mismatch. Rollback về staged environment được phê duyệt trước khi chuyển hardware.

[Tài liệu liên quan](REPRODUCIBILITY_MANIFEST.md).
