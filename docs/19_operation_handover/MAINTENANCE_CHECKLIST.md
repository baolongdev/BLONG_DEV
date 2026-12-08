# Checklist theo dõi phiên bản và thiết bị

> Cập nhật 2026-12-08 · OPS-10 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

- [ ] Ghi root revision và vendor/firmware/toolchain đã duyệt.
- [ ] Đối chiếu asset checksum, map revision, log retention và backup restore.
- [ ] Đọc nước rút dung lượng ổ đĩa, tuổi dữ liệu và thermal/BMS history theo điều kiện đo.
- [ ] Cập nhật extrinsic và profile khi thay gá/sensor qua checklist calibration, sau nghiệm thu.
- [ ] Xem control contract, paths, timeout và safety test khi đổi middleware.
- [ ] Rà soát profile voice, danh sách tool, thời hạn token và consent trước demo.

[Chỉ mục cấu hình](../inventory/CONFIGURATION_INDEX.md) · [Maintenance guide](../MAINTENANCE_GUIDE.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Maintainer theo ca và sau thay đổi. Dùng profile và quyền được người phụ trách chỉ định.

Ghi version/asset trước và sau hoạt động. Kiểm pin/nhiệt và hồ sơ sử dụng, disc capacity, log rotation, nguồn camera, checksum và expiry quyền voice. So đồ thị dependency nếu overlay/service đổi.

Nếu đổi gá hoặc tool, đánh dấu calibration cần tái thẩm định. Nếu đổi safety schema, kiểm fixture về guard/mux, timeouts và ownership trước review.

[Tài liệu liên quan](CALIBRATION_CHECKLIST.md).
