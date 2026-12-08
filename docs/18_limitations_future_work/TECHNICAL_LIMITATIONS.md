# Hạn chế kỹ thuật và tiêu chí xác minh

> Cập nhật 2026-12-08 · LIMIT-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · EXPERIMENTAL · nhiều mục cần xác nhận

| Hiện tượng báo cáo | Evidence và mức tin cậy | Cách giảm thiểu hiện tại | Kiểm chứng cần làm |
| --- | --- | --- | --- |
| Chiều cao ~1,35 m và vùng 60–80 cm | Số liệu trong đề bài. Định nghĩa chiều cao thao tác, tầm với hay vùng làm việc chưa xác nhận | Dùng target và limits theo phần [IK](../09_manipulation/BIMANUAL_INVERSE_KINEMATICS.md), kiểm preview | Đo volume reach theo stance, tool, tải, hướng tiếp cận và độ lặp lại |
| Pin 30–45 phút hoặc 1,5–2 giờ | Số liệu mô tả khác nhau. Không tìm được protocol dùng chung, SOC đầu/cuối hoặc profile tác vụ tương ứng trong bằng chứng được kiểm | Theo dõi BMS. Chốt ngưỡng operator | Chạy duty cycle xác định theo tốc độ, tải, thermal, SOC và ngày pin. Báo dải theo từng profile |
| Thay đổi góc đầu làm lệch LiDAR | Tĩnh: body/adapter dùng mount config cố định. Cơ chế và biên độ thực REQUIRES HARDWARE VALIDATION | Đánh giá TF và duy trì cấu hình đầu đã dùng khi khảo sát | Ghi joint pose, cloud và ground truth đa góc, tách map drift và extrinsic |
| Thùng che camera hoặc LiDAR | Khả dĩ theo hình học, thiếu định lượng vùng mù theo tải | Kiểm frame, health và quan sát trực tiếp | Visibility theo hướng và độ cao. Thử vật thật dưới che khuất |
| Thùng xuất hiện như obstacle | E06 có probe footprint/clearance, nguyên nhân theo từng thử chưa tổng quát | Dynamic footprint và self-filter theo polygon | Benchmark nhầm self-return/vật cản thật, giữ khoảng dừng |
| Motor nóng dưới tải | Code thu telemetry. Chuỗi mẫu công suất, nhiệt, duty cycle và ngưỡng vendor NOT VERIFIED | Theo dõi nguồn/nhiệt theo operator | Đo tải có giám sát, đủ sensor metadata và điều kiện dừng được duyệt |
| Sai số cơ khí và độ lặp lại | E03/04 có sai lệch chẩn đoán, chưa tách backlash/offset/pose | Preview, holdout và xác minh palm | Đo pose tool độc lập, lặp tiến–lùi đặt thùng và fit error budget |
| Localization và gắp theo map | E09 phục hồi lịch sử, E04 extrinsic chẩn đoán | Map goal rồi visual alignment và đo lại theo robot frame | Survey độc lập trước/sau approach, thống kê error theo map/stance |
| Latency và tài nguyên | E02/E03 có compute/recording, thiếu decision-to-command và load CPU/GPU theo tác vụ | Giảm overlay theo supervisor, tách work queue | Trace stamp nguồn, perception, planner, RPC/feedback, queue, CPU/GPU p50/p95 |
| Chất lượng voice | E07/E08 test và lịch sử, upstream/cấu hình live chưa xác nhận | Local wake, gap phát-nghe, allowlist MCP | Đánh giá wake, WER và response latency theo mode thiết bị và tiếng ồn |

E02–E09 có điều kiện cụ thể trong [chỉ mục bằng chứng](../inventory/EVIDENCE_INDEX.md). Không biến giả thuyết hiện tượng thành kết luận nguyên nhân khi chưa có kiểm chứng độc lập.

## Lộ trình visual servoing có kiểm soát

**PROPOSED ARCHITECTURE.** Luồng hiện tại hiệu chỉnh theo từng goal rồi lấy lại pose, thử nghiệm Python/C++ có profile khác nhau. Điều khiển bám liên tục trong dự án chỉ nên được đánh giá theo implementation cụ thể. Tự động visual servoing hai tay dựa trên contact, tự cân bằng và tune online chưa được xác minh.

Một nghiên cứu so sánh có thể giữ DRY-RUN cho controller mới: dùng sai số body-frame và uncertainty theo thời gian, giới hạn correction theo tầm nhìn, tuổi đo, tốc độ robot, joint bounds và clearance. So predicted correction với pose reference, thống kê hiệu chỉnh đổi dấu và chặn khi mất target. Sau nghiệm thu offline, phiên hardware cần giám sát, rollback và giữ guard/mux. Đánh giá so discrete reobserve bằng cùng scene/tải, giữ lệnh, pose nguồn, phản hồi thực, thời gian và interventions. [Metric](../16_testing_validation/EVALUATION_PROTOCOLS.md) · [Debt](../engineering_decisions/TECHNICAL_DEBT_REGISTER.md).
