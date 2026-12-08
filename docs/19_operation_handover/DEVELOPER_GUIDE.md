# Hướng dẫn phát triển và truy xuất lỗi

> Cập nhật 2026-12-08 · OPS-06 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

Tìm owner bằng [module inventory](../inventory/MODULE_INVENTORY.md), sau đó pin revision root và checkout phụ cần lịch sử. Tái lập tối thiểu trong fixture không đưa lệnh đến robot. Kiểm hợp đồng từ interface schema, launch remaps, REST router và driver. ROS packages có CMake/ament hoặc setup.py. Dashboard có FastAPI, Pytest và Vitest. Các thiết bị SDK có test fixture riêng.

Khi thay giao diện, cập nhật consumer, producer, docs module, diagram và evidence status. Đối chiếu ROS qos, clocks và frame qua biên. Lưu reproduction artifact đã lọc bí mật và tham chiếu commit. [Maintenance guide](../MAINTENANCE_GUIDE.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Kỹ sư tiếp quản source. Dùng profile và quyền được người phụ trách chỉ định.

Chọn entry point theo inventory rồi lần import, callback và consumer. Từ source pin kiểm config values, launch args và runtime observations theo evidence. Replay fixture/serializations, không cần tạo participant live.

Khi phát hiện hai implementations, ghi route và branch thực dùng. Pin fixture và test validation plus failure propagation trước khi đề xuất thay source.

[Tài liệu liên quan](REPRODUCIBILITY_MANIFEST.md).
