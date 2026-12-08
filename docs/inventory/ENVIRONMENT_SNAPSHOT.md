# Ảnh chụp môi trường triển khai

> Cập nhật 2026-12-08 · INV-ENV · Revision `290c1b0fc1d32f7da332255745079185e215e235` · VERIFIED trong phạm vi đọc tại chỗ

| Hạng mục | Quan sát 08/12/2026 | Nguồn đọc |
| --- | --- | --- |
| Máy | Device tree: NVIDIA Orin NX Developer Kit, aarch64, 8 CPU logic | `/proc/device-tree/model`, `uname -mr`, `nproc` |
| Tài nguyên | RAM 15 GiB hiển thị, filesystem workspace 1,9 TiB | `free -h`, `df -h .` |
| Hệ điều hành | Ubuntu 22.04, kernel 5.10.104-tegra. NVIDIA release R35.3.1 | `/etc/os-release`, `uname -mr`, `/etc/nv_tegra_release` |
| Toolchain | Python 3.10.12, GCC 11.4.0, CMake 3.22.1, Node 20.20.2, npm 10.8.2 | Lệnh đọc phiên bản |
| ROS | Có prefix Humble và Foxy. Có prefix Noetic là ROS 1. Package navigation2 Humble 1.1.20 | `/opt/ros`, `dpkg-query` |
| GPU software | Thư mục CUDA 11.4. Package cuDNN 8.6.0.166, TensorRT 8.5.2, đều ghi cuda11.4 | Listing và database package. PyTorch/venv thực tế CONFIGURATION NOT VERIFIED |
| Camera software | librealsense2 2.58.3 theo database cài đặt | `dpkg-query`. Dùng ngoài phạm vi package này chưa xác nhận |
| Interface | `eth0` và `wlan0` UP theo kernel. Không đo đường đi DDS | `ip -br link`. Định danh mạng và topology cần xác nhận |
| systemd | `foundationpose.service`, `g1-nav-controller.service`, `realsense-rgbd.service` đều active/running. Không thấy installed unit `g1-box-alignment.service` | `systemctl list-units` và `systemctl show` đọc tại chỗ |
| Process | Tên tiến trình có `ros2`, `bt_navigator` và executable RealSense | `ps` chỉ đọc tên. Chưa xác minh graph, lifecycle và hoạt động đầu cuối |
| RealSense argv | `realsense_rgbd_service_node` yêu cầu 640 × 480, 15 fps | Chỉ đọc flag đã lọc từ cgroup. Không đo tần suất publish |
| Pose worker argv | `foundationpose_dds.py` chạy với `finetuned-yolo`, RGB compressed, `resilient`, rate mục tiêu 10 Hz và basename mesh `box.obj` | Chỉ đọc flag đã lọc từ cgroup. Chưa xác minh digest của model/mesh, nhịp thực hoặc kết quả live |
| Nav argv | `robot_nav.launch.py` chạy với Collision Monitor không bật, state changes và velocity commands bật trong launch | Chỉ đọc flag. Chưa quan sát phát lệnh, lifecycle, health hoặc chuyển động |

**Phân biệt phạm vi.** G1 EDU 29 khớp được mô tả qua [URDF](../../web_dashboard/frontend/public/models/g1/g1_29dof.urdf), các định danh khớp trong [constants](../../web_dashboard/backend/constants.py) và [feedback lịch sử](../../g1_paper_experiments/experiment_data_g1_2026-10-23/PDF_MEASURED_RESULTS_2026-10-23.md). Danh sách motor/time sampling trên LowState có thể rộng hơn tập joint có tên. Phiên bản phần cứng, firmware, dòng nguồn, pin, topology người vận hành và thiết bị nghe/nói đang được dùng: REQUIRES DEVELOPER CONFIRMATION. Audit không đọc giá trị cấu hình bí mật, không phát hiện DDS chủ động và không tiếp xúc phần cứng.
