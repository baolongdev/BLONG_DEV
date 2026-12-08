# Bắt đầu với snapshot

> Cập nhật 2026-12-08 · OPS-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

Đọc [Kiến trúc](../01_system_architecture/SYSTEM_ARCHITECTURE.md) và [System status](../SYSTEM_STATUS.md) để xác định mình đang xem phiên nào. Nhận checkout `baolongdev/BLONG_DEV` theo quyền của bên bàn giao và ghi lại `git rev-parse HEAD`. Snapshot gốc chứa mã module. Dùng [repository map](../inventory/REPOSITORY_MAP.md) để chọn checkout con khi cần lịch sử riêng.

Đối chiếu [dependency matrix](../inventory/DEPENDENCY_MATRIX.md), tải tài sản được cấp quyền và phục hồi vào bản clone tách. Kiểm README, đọc evidence E02/E03 trước bước thử live. Khi dựng thử UI/API dùng OAuth/credentials/site policy đã cấp, driver mock hoặc dữ liệu đã ghi. Đi tới [deployment](DEPLOYMENT_GUIDE.md) khi môi trường đã được xác nhận.

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Kỹ sư mới đọc snapshot ở môi trường staging. Dùng profile và quyền được người phụ trách chỉ định.

Xác nhận revision và danh sách tài sản có quyền. Mở source/config index và tìm owner theo chức năng. Kiểm tra rằng fixture đọc được trước khi chú ý đến robot live.

Đầu ra là bảng pin, links và phạm vi quyền. Nếu asset/firmware chưa có, ghi BLOCKED và gửi yêu cầu owner. Giữ các route mutation không dùng trong hoạt động tìm hiểu.

[Tài liệu liên quan](REPRODUCIBILITY_MANIFEST.md).
