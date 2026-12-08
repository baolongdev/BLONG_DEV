# Checklist nghiệm thu bàn giao

> Cập nhật 2026-12-08 · OPS-13 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

- [ ] Người nhận có workspace snapshot, license/phạm vi quyền đọc và mốc revision.
- [ ] Mô-đun đã có owner tiếp quản và route/entry point.
- [ ] Nhận Model/mesh, map, venv, calibration, pin firmware và manifest.
- [ ] Tái phân tích được evidence E02/E03 và chạy test offline theo quyền.
- [ ] Ký điều kiện an toàn cho demo live và ghi chức năng còn experimental.
- [ ] Cấp profile voice qua kênh an toàn, kiểm policy dữ liệu và nội dung đối tác.
- [ ] Xác nhận, ghi ngày và người phê duyệt mọi mục NOT VERIFIED trước khi đổi trạng thái.

[Tiến độ và câu hỏi](../DOCUMENTATION_PROGRESS.md) · [Hồ sơ báo cáo](../report_sections/README.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Người giao và người nhận hệ thống. Dùng profile và quyền được người phụ trách chỉ định.

Đối chiếu quyền clone và media, manifest tài sản, phiên bản phần cứng và phản hồi các câu hỏi developer. Đi thử với evidence offline trước. Chốt các mục cần owner, thời điểm và tài sản còn thiếu.

Acceptance gồm mở được docs, tìm đúng source/read method, phục hồi dữ liệu staging và mô tả đúng limit. Nghiệm thu motion/production là quy trình riêng cần điều kiện giám sát.

[Tài liệu liên quan](REPRODUCIBILITY_MANIFEST.md).
