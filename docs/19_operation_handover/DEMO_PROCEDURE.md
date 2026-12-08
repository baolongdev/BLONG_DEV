# Demo chia theo điều kiện bằng chứng

> Cập nhật 2026-12-08 · OPS-04 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · HƯỚNG DẪN · runtime tùy môi trường

Demo Xiaozhi: xác nhận profile test READY và nguồn audio, thử câu chào và identity, một truy vấn HEINEKEN có nguồn, một telemetry read, một câu follow-up. Ghi kết quả từng bước mà không lưu giọng nếu chưa được cho phép. [Triển khai Xiaozhi](../13_xiaozhi_ai/DEPLOYMENT_GUIDE.md).

Demo thùng: bắt đầu bằng playback E02 và dry-run E05, dùng pose preview và so transform. Nếu demo thật được phê duyệt, tách navigation/approach khỏi xác nhận contact, lift, carry và release tại từng bước. Người giám sát xác minh clearance, tình trạng giữ và vật cản thật. Demo có giám sát ghi đúng level semi-autonomous và các phần thao tác tay. [Luồng thùng carton](../10_box_handling/BOX_HANDLING_WORKFLOW.md).

## Thực hiện và bàn giao kết quả

**Người dùng và điều kiện.** Nhóm trình diễn voice hoặc carton có giám sát. Dùng profile và quyền được người phụ trách chỉ định.

Duyệt graph, scene, box size, credits/permission nguồn HEINEKEN và mode thiết bị. Demo quan sát trước. Với demo carton, ghi operator confirmation rõ ở chặng tiếp xúc, nâng, mang và đặt.

Dừng tại pose stale, arm reject, unknown load, costmap chưa refresh hoặc voice profile sai. Tách demo video playback và robot thật trong lời dẫn.

[Tài liệu liên quan](DIAGNOSTIC_PLAYBOOKS.md).
