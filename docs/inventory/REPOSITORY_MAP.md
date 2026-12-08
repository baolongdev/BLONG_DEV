# Bản đồ repository và phạm vi mã

> Cập nhật 2026-12-08 · INV-REPO · Revision `290c1b0fc1d32f7da332255745079185e215e235` · VERIFIED từ Git local

| Đường dẫn | Nhánh · HEAD | Working tree trước khi viết | Vai trò |
| --- | --- | --- | --- |
| Workspace gốc | main · `290c1b0fc1d32f7da332255745079185e215e235` | Sạch | Snapshot bàn giao có mã hiện hành và bằng chứng |
| [`apriltag/`](../../apriltag/README.md) | main · `6e1b954ad893657322ebed1341a9ac6d5b522af6` | Sạch | Marker/reference pose |
| [`arm_ctrl/`](../../arm_ctrl/README.md) | master · `10335c7d4ac8f5a99c2709c4cc495889e62f3d64` | 1 thay đổi | Thư viện điều khiển tay. Dashboard có bản tích hợp riêng |
| [`hand_ctrl/`](../../hand_ctrl/README.md) | master · `94347b390e40db71e120414608bd220ac4370c6f` | Sạch | CLI/TUI/API Inspire |
| [`image-marker/`](../../image-marker) | master · `c06ebd8ee17cb0c91715cff4c3878e8ab0d687fa` | Sạch | Marker ảnh dựa trên browser |
| [`ip-camera-viewer/`](../../ip-camera-viewer/README.md) | main · `e3da841bf6d7ea366bf39794de9b57474de56273` | Sạch | Công cụ camera IP riêng |
| [`web_dashboard/`](../../web_dashboard/README.md) | dev · `bb5066d68e7c8ec125553e64f24469c6456305d5` | 41 thay đổi gồm tệp mới | HMI, backend, kịch bản, Xiaozhi |
| [`unitreeg1_ws/`](../../unitreeg1_ws/README.md) | Snapshot gốc | Không có Git root độc lập tại vị trí khảo sát | ROS 2, cảm nhận, systemd |
| [`g1_paper_experiments/`](../../g1_paper_experiments/README.md) | Snapshot gốc | Theo workspace gốc | Contract, tool thí nghiệm, export và bản sao lịch sử |

Nhánh và commit con là HEAD của checkout tại chỗ. Tài liệu mới dùng revision của repo gốc, nơi snapshot chứa phần mã hiện hành của checkout con. Thư mục `robot_handoff` dưới gói nghiên cứu chứa bản sao theo mốc lịch sử để đối chiếu. Đọc mã hiện hành của workspace trước khi dùng bản sao này. Sử dụng [chỉ mục cấu hình](CONFIGURATION_INDEX.md) để tìm entry point, schema và tài sản liên quan. Không thấy Dockerfile/Compose hay Xacro trong danh sách tệp theo dõi của snapshot. Weight và SLAM vendor nằm ngoài phạm vi Git này.

## Xuất xứ nhóm mã dễ nhầm

- `unitreeg1_ws/src` chứa node tích hợp đang được snapshot theo root. Các unitree_api/hg schema là vendor-derived. Không suy thứ tự triển khai thực qua thư mục bản sao trong `g1_paper_experiments/robot_handoff`.
- `web_dashboard/backend/drivers` đồng thời có Nav2 bridge, Python occupancy/path, detector và các đường media. Sự hiện diện của code khác với trạng thái active của một profile.
- Các preset CLI/SDK của `arm_ctrl` và `hand_ctrl` có checkout lịch sử. Dashboard cũng có đường tích hợp và module g1sdk, nên thay package độc lập không tự làm runtime dashboard đổi.
- Tool nghiên cứu nằm ở `g1_paper_experiments/tools/`, scripts test/chẩn đoán nằm trong `unitreeg1_ws` và test ứng dụng. User clip là đường frontend. Chưa xác định repository bên ngoài cho VR/retarget, firmware SLAM và source server Xiaozhi. [Danh mục asset và provider](../19_operation_handover/REPRODUCIBILITY_MANIFEST.md).
