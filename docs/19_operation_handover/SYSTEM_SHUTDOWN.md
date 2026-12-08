# Kết thúc phiên và tắt hệ thống

> Cập nhật 2026-12-08 · OPS-03 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

Trong phiên được duyệt, dừng runner/goal bằng UI, xác nhận robot đã dừng theo quy trình phần cứng, xác nhận thùng được đỡ và tháo lực theo operator. Kết thúc voice và kiểm capture đã ngừng. Nếu giữ tải, điều phối công việc với người giám sát trước khi release hoặc cắt nguồn.

Ghi trạng thái và copy dữ liệu được phép. Thứ tự dừng service, nếu cần, đi theo phía consumer trước: alignment và tác vụ → voice/UI/backend nếu thuộc phiên → worker FoundationPose → publisher RealSense. Bàn giao operator quyết định thời điểm dừng Nav/localization và nguồn robot theo quy trình nhà sản xuất. Không mặc định stop process là dừng cơ khí. [Safety](../15_safety_reliability/SAFETY_ARCHITECTURE.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Operator và người giám sát. Dùng profile và quyền được người phụ trách chỉ định.

Ghi tác vụ nào đang giữ tải, nguồn command, frame sensor và phiên voice. Dừng tác vụ theo quy trình đã nghiệm thu. Xác nhận terminal, nguồn lệnh và holding an toàn trước khi ngắt các consumer.

Ack stop không thay thế quan sát cơ khí hoặc trạng thái thread. Giữ vùng thử kiểm soát nếu timeout, tải còn treo hoặc mất feedback rồi chuyển người trực tiếp phụ trách.

[Tài liệu liên quan](PRE_OPERATION_SAFETY_CHECKLIST.md).
