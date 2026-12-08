# Hạn chế kỹ thuật

> Cập nhật 2026-12-08 · RPT-15 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · TỔNG HỢP · kiểm chứng theo evidence

## Bối cảnh và mục tiêu

Kết quả ngoài thực địa phụ thuộc độ chính xác cơ khí, workspace tay, pin/nhiệt, visibility sensor, định vị và năng lực xử lý. Mục tiêu thảo luận là làm rõ đâu là thiếu phép đo và đâu là lỗi đã ghi.

## Cơ sở phương pháp và kiến trúc

Phân tích error budget từ camera đến frame robot, tới target IK và feedback thực. Dùng dynamic footprint cho tình huống thùng tự phản xạ, đồng thời giữ vùng để quan sát vật cản thật. [Sơ đồ nguồn](../assets/diagrams/README.md).

## Kết quả theo bằng chứng

E04 đánh dấu extrinsic chưa validated, E06 chỉ có probe carry có giám sát, E09 ghi tình huống localization. Dải pin và reach được nêu trong yêu cầu chưa có protocol đối chiếu.

## Thảo luận và giới hạn

Cần đo nguồn và nhiệt theo duty cycle, sai số theo góc đầu, geometry khi mang tải, độ lặp lại và latency ở mức quyết định. Không chọn một giá trị pin đại diện khi thiếu điều kiện.

## Tham chiếu

- [Tài liệu kỹ thuật gốc](../18_limitations_future_work/TECHNICAL_LIMITATIONS.md)
- [Chỉ mục bằng chứng và nguồn gốc số liệu](../inventory/EVIDENCE_INDEX.md)
- [Trạng thái hiện thực](../SYSTEM_STATUS.md)

## English research abstract

Pose and manipulation error accumulate across sensing, coordinate transformations, localization and mechanics. Hardware limits require independently designed measurements.

## Sai số lan truyền và failure physics

Một extrinsic có góc sai nhỏ gây vị trí sai tăng theo khoảng cách tới camera. Tool offset thêm bias ngay cả khi FK residual thấp. Thùng che đường nhìn và giữ self-reflection gần người/vật, nên footprint phải cân bằng loại điểm tự thân với bảo toàn clearance. Pin, nhiệt và duty cycle chi phối thời lượng thử.

## Kết luận chương và điều kiện trích dẫn

Tách vấn đề đã thấy như carry probes và CAL05 diagnostic khỏi giả thuyết như thermal overload. Dải reach 60–80 cm cần định nghĩa đại lượng, dải pin cần protocol trước ghi kết quả chính thức.

[Phương pháp và điểm nguồn](../18_limitations_future_work/TECHNICAL_LIMITATIONS.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).
