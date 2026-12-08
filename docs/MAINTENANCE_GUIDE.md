# Bảo trì tài liệu theo thay đổi mã nguồn

> Cập nhật 2026-12-08 · DOC-MAINT · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN

| Thay đổi | Tài liệu và kiểm tra đi cùng |
| --- | --- |
| Thêm module | ID, source repo/revision, entry point, I/O, dependencies, runtime component, trạng thái, evidence và link ở inventory/index |
| Thay đổi interface | Cập nhật publisher/consumer, QoS/type/schema, units/frame, error handling, diagram và test contract |
| Thay calibration | Pin sensor/model/TF, hướng biến đổi, tập fit/holdout và nguồn giá trị. Chỉ cập nhật deploy sau phê duyệt |
| Đổi dependency/asset | Pin phiên bản, firmware, URL nguồn được phép, checksum và license, rồi sửa manifest và setup |
| Đổi safety/permissions | Review operator, ownership, lease, watchdog, status. Cập nhật quy trình dừng, status và evidence |
| Có kết quả mới | Ghi ngày, revision, fixture, dữ liệu và giới hạn. Cập nhật báo cáo và index bằng Evidence ID |

Checklist review: kiểm đường dẫn và anchors, render Mermaid, so source path/symbol và giá trị default/config/runtime, rà thông tin nội bộ và bảo toàn mô tả theo phạm vi thử. Chỉ dùng VERIFIED sau khi đính kèm evidence phù hợp. Mọi discovery của tài liệu trước hết đi theo dữ liệu read-only. [Trạng thái](SYSTEM_STATUS.md) · [Changelog](CHANGELOG.md) · [Evidence](inventory/EVIDENCE_INDEX.md).
