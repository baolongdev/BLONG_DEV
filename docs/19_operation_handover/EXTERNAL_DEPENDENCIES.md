# Dependency ngoài checkout và người giao

> Cập nhật 2026-12-08 · OPS-14 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

| Nhóm | Cần nhận | Cách kiểm |
| --- | --- | --- |
| Unitree | Firmware, SDK2, schema và quyền deploy robot | Khớp version/ABI với overlay và SDK |
| SLAM vendor | Chủ sở hữu service, license, phương thức cấp map | SOURCE CODE NOT FOUND trong checkout |
| FoundationPose/YOLO | Source upstream, extension, weight/torchscript, license | Pin commit và manifest hash |
| Inspire/Tasmota | Firmware, network, profile kênh và safety | Test khoanh vùng với người vận hành |
| Xiaozhi | OTA/activation, server model và policy retention | Verify trên profile test |

[Ma trận](../inventory/DEPENDENCY_MATRIX.md) · [Tài sản](MODEL_AND_DATA_ASSETS.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Maintainer và quản trị quyền. Dùng profile và quyền được người phụ trách chỉ định.

Xác định ai sở hữu firmware Unitree, map vendor, weights, Inspire/Tasmota và Xiaozhi server. Thu version/hash/license theo quyền, ghi image/toolchain tương thích và profile test.

Nếu source/license hoặc server role không rõ, ghi BLOCKED và người phụ trách. Không dùng online download tùy ý để thay gói đã được chứng minh.

[Tài liệu liên quan](REPRODUCIBILITY_MANIFEST.md).
