# Sự cố đã ghi và điều kiện cần theo dõi

> Cập nhật 2026-12-08 · OPS-12 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

| Sự cố | Nguồn | Việc còn thiếu |
| --- | --- | --- |
| SLAM/localization cần phục hồi | E09 | Xác định root cause firmware và fixture tái lập |
| Footprint carry ảnh hưởng clearance/planning | E06 | Thử vật cản thật và vùng mù |
| Kết quả camera–body khác theo dataset | E04 | Reference độc lập, yaw survey |
| Sai lệch palm ngoài residual | E03 | Mốc đo tool và đồng bộ dưới tải |
| Wake word/echo và profile actual | E07, E08 | Đo indoor noise và xác nhận upstream |

[Chỉ mục E03–E09](../inventory/EVIDENCE_INDEX.md) · [Hạn chế](../18_limitations_future_work/TECHNICAL_LIMITATIONS.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Người xử lý sự cố và người soạn báo cáo. Dùng profile và quyền được người phụ trách chỉ định.

Gắn incident ID theo symptom/lớp. Đọc failure database, ghi trial metadata và evidence. Phân biệt missing evidence, failure thực và lỗi suy ra từ source branch.

Chỉ hạ severity sau fixture/điều kiện đủ. Khi chưa rõ robot ở trạng thái nào, ưu tiên giữ dừng và chẩn đoán bằng log đã được duyệt.

[Tài liệu liên quan](DIAGNOSTIC_PLAYBOOKS.md).
