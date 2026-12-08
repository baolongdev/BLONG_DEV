# Hướng dẫn operator theo màn hình

> Cập nhật 2026-12-08 · OPS-05 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

Dashboard quan sát → xác minh kết nối, frame, tuổi trạng thái và nguồn điều khiển. Nav panel → chỉ chọn goal khi bản đồ và robot cùng frame, costmap mới và payload ready. 3D/IK → xem trước, đọc residual và xác nhận giới hạn áp. Script panel → kiểm graph, kiểm điều kiện dừng, xác minh từng trạng thái driver. Voice panel → xác minh mic/loa theo mode và trạng thái READY.

Khi có failure, dừng theo quy trình được duyệt, lưu thời gian/symptom, block/goal ID và snapshot đã redact. Hiểu UNKNOWN là trạng thái cần xác minh. Đọc [dashboard](../11_web_dashboard/FRONTEND_BACKEND_AND_STREAMS.md), [safety](../15_safety_reliability/SAFETY_ARCHITECTURE.md) và [chẩn đoán](../17_troubleshooting/DIAGNOSTIC_MATRICES.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Operator được cấp phiên điều khiển. Dùng profile và quyền được người phụ trách chỉ định.

Trước điều khiển xác nhận phiên/tab, chế độ load và map. Đối chiếu chart sensor age với state. Khi chọn tác vụ, ghi goal/task id, frame, mode, người giám sát và trạng thái dừng.

Nếu thao tác chưa bắt đầu, không gửi lặp khi chưa xác minh lệnh trước. Khi trạng thái không rõ, dùng quy trình dừng đã được phê duyệt, giữ quyền của operator hiện tại và chuyển chẩn đoán read-only.

[Tài liệu liên quan](SYSTEM_SHUTDOWN.md).
