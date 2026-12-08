# Workspace, build profile và thứ tự service

> Cập nhật 2026-12-08 · DEP-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED · config máy đích cần chốt

**English technical abstract.** ROS overlays, camera ownership and an isolated perception environment are required before dependent services can provide ready data.

| Cấu phần | Entry point checkout | Điều kiện readiness |
| --- | --- | --- |
| ROS overlay | [env.sh](../../unitreeg1_ws/scripts/env.sh), [workspace build](../../unitreeg1_ws/README.md) | Humble, install overlay, RMW/DDS profile chính xác |
| Camera | [systemd template](../../unitreeg1_ws/src/realsense_rgbd_service/systemd/realsense-rgbd.service), native package | Một owner, frame/CameraInfo có stamp hợp lệ |
| Tracker | [foundationpose.service](../../unitreeg1_ws/systemd/foundationpose.service), [supervisor](../../unitreeg1_ws/scripts/foundationpose_service.py) | Camera, venv và mesh/weights, status valid |
| Nav controller | [g1-nav-controller.service](../../unitreeg1_ws/systemd/g1-nav-controller.service), [wrapper](../../unitreeg1_ws/scripts/run_g1_nav_controller.sh) | Network, FB/DDS, TF và lifecycle. Operator xác nhận profile |
| Box alignment ROS | [g1-box-alignment.service](../../unitreeg1_ws/systemd/g1-box-alignment.service), [wrapper](../../unitreeg1_ws/scripts/run_g1_box_alignment.sh) | Sau Nav/tracker. Wrapper checkout dùng dry-run |
| Dashboard | [server.py](../../web_dashboard/backend/server.py) và [package.json](../../web_dashboard/frontend/package.json) | Profile xác thực, browser origin và các nguồn dữ liệu |
| Voice | [one_click.py](../../web_dashboard/backend/xiaozhi/one_click.py) | Backend, profile OTA, quyền audio, server READY |

`Wants` và `After` chỉ mô tả ordering systemd. Đối chiếu từng unit path và override với máy đích trước thao tác. Một số template tham chiếu đường dẫn site cũ. Dùng `<WORKSPACE>`, `<PERCEPTION_VENV>` trong hồ sơ bàn giao. ROS2 graph/service đang bật chưa được khảo sát trực tiếp. [Snapshot](../inventory/ENVIRONMENT_SNAPSHOT.md) · [Startup graph](../assets/diagrams/README.md#15-startup-dependencies) · [Bàn giao](../19_operation_handover/SYSTEM_STARTUP.md).

## Các mức readiness

| Chứng cứ | Có thể kết luận | Bằng chứng bổ sung khi bàn giao |
| --- | --- | --- |
| Template trong Git | Dependency ordering, default và entry point | So path, environment allowlist và version installed unit |
| Unit active và PID | Process hiện diện tại thời điểm đọc | Ghi selected argv đã redact, file overlay và parent/child worker |
| Stream được publish | Publisher thực sự có dữ liệu | Kiểm stamp, frame, type và QoS |
| Consumer ready | Đã qua các gate dữ liệu hoặc quyền tại consumer | Kiểm status đúng module, age và lý do reject |
| Demo có kết quả | Chỉ xác nhận theo mục tiêu và dữ liệu ghi của trial | Đính hardware mode, tải, profile, revision và outcome |

Trên Orin NX, CUDA directory và package TensorRT/cuDNN đã có dấu vết theo E01. Venv PyTorch và binary extension của worker cần manifest cài đặt độc lập. Backend không nên lấy venv perception làm nguồn mặc định vì khác ABI/runtime. Profile triển khai có absolute path trong template, còn release source có root khác. Xác minh entry point bằng bảng mapping repository-relative → máy đích trên host được phép. [Manifest phục hồi](../19_operation_handover/REPRODUCIBILITY_MANIFEST.md).
