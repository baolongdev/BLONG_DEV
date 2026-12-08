# Lưu/nạp bản đồ và các lớp grid

> Cập nhật 2026-12-08 · MAP-02/GRID · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · E09

**English technical abstract.** Managed Nav2 map routes and diagnostic occupancy grids use separate coordinate contracts.

Nav managed có GET `/api/navigation/map`, `/pose`, `/plan`, POST `/api/navigation/maps/save` và `/load`. Luồng save/load nối service robot và trạng thái Nav. Bàn giao map cần xác nhận frame, resolution, origin, ảnh/metadata và bản localization. Khi load, xác nhận pose map, TF, costmap và freshness.

API chẩn đoán `/api/sensors/livox/occupancy2d` trả width/height/res và payload grid trong legacy mode. `/api/sensors/livox/slam/pose` trả 28 byte float32 little-endian theo thứ tự x, y, z, qw, qx, qy, qz. Cần xác minh frame riêng trước khi dùng dữ liệu grid chung với Nav2. [Nav routes](../../web_dashboard/backend/api/navigation_api.py) · [Grid routes](../../web_dashboard/backend/api/map2d_api.py) · [SLAM/TF](SLAM_LOCALIZATION_TF.md).

## Đường Python trong dashboard và Nav2

`occupancy_2d.integrate_frame` tích lũy dữ liệu vào lưới của dashboard. `get_grid_wire` và `get_costmap_wire` đóng gói cho API. `path_planner._compute_path` liên hệ grid với planning trong route `/api/sensors/livox/plan`; preview có handler riêng. `mppi_follow.MPPIFollower` là implementation Python song song controller Nav2. Refactor hoặc khôi phục profile phải truy route gọi driver cụ thể. Đầu ra của Python preview và Nav2 plan không được kết hợp khi origin/frame/resolution không cùng provenance.

`occ2d_core.cpp` và binding `occ2d_native.py` ghi nhận đường native cho phép xử lý grid trong backend. Khi giao môi trường, xác nhận binary native/ABI từ profile thực tế và khác biệt output Python/native trên fixture quan sát. [Grid worker](../../web_dashboard/backend/drivers/occupancy_2d.py#L274) · [Path planner](../../web_dashboard/backend/drivers/path_planner.py#L204) · [Native binding](../../web_dashboard/backend/native/occ2d_native.py) · [MPPI Python](../../web_dashboard/backend/drivers/mppi_follow.py#L70).
