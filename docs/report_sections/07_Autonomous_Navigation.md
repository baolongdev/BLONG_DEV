# Dẫn đường theo mục tiêu

> Cập nhật 2026-12-08 · RPT-07 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Mục tiêu dẫn đường là đưa G1 tới vị trí gần thùng trong khi theo dõi clearance và điều kiện dừng. Stack sử dụng planner toàn cục và tối ưu điều khiển ngắn hạn.

## Cơ sở phương pháp và kiến trúc

Smac State Lattice tính đường qua primitive, MPPI Omni theo đường. Chuỗi smoother–mux–guard giới hạn đường chuyển lệnh vào SDK. BT chờ và tái lập đường hữu hạn khi lỗi tạm thời. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E06 ghi các probe có giám sát, E07 có contract goal completion và retry. Goal checker và latch có triển khai tĩnh.

## Thảo luận và giới hạn

Cần đánh giá sai số ở đích bằng mốc độc lập, đặc biệt dưới tải và gần vật cản. Status success theo map không bảo đảm stance cơ khí đúng.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../07_navigation/NAV2_PLANNER_CONTROLLER.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

A State Lattice planner and MPPI Omni controller provide a goal-driven pipeline with supervised command gating and bounded recovery.

## Tối ưu đường đi và cơ chế veto

Planner chọn chuỗi primitive theo geom/costmap. Controller lấy mẫu twist theo mục tiêu ngắn hạn. Smoother, mux, guard và bridge độc lập giám sát biến thiên lệnh và freshness. Latch goal terminal ngắt nguồn dù input chậm còn đến. Collision Monitor là nhánh theo launch profile.

## Kết luận chương và điều kiện trích dẫn

Phân tích performance cần latch trace và mốc survey của final pose. E06 chỉ bao phủ một số thử mang tải. Tách route alignment với retry Nav2 thông thường để không đánh giá chung timeout và behavior tree.

[Phương pháp và điểm nguồn](../07_navigation/NAV2_PLANNER_CONTROLLER.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
