# Telemetry, IMU, khớp, pin và cảnh báo

> Cập nhật 2026-12-08 · MID-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · VERIFIED feedback lịch sử · IMPLEMENTED dashboard

**English technical abstract.** Robot and host snapshots feed dashboard health, visualization and selected read-only tools. Timestamp and availability govern interpretation.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Dashboard và MCP tiêu thụ snapshot motor, IMU, odometry, BMS và tài nguyên máy. Nguồn cảm biến, thời điểm và trạng thái connection đi kèm dữ liệu.

## 2. Cơ sở lý thuyết

Telemetry là mẫu trạng thái theo thời gian. Nhịp publisher, nhịp nhận, nhịp UI và nhịp recorder là các đại lượng độc lập. So sánh nhiều nguồn đòi hỏi clock alignment và quy tắc xử lý stale.

## 3. Kiến trúc và luồng dữ liệu

LowState → snapshot sensors → UI/robot model và MCP. BMS → battery metrics/alerts. Odometry và system monitor cung cấp nhánh thông tin riêng.

## 4. Hiện thực trong mã nguồn

`sensors.get_latest()` cung cấp mẫu hiện thời. `battery.get_battery()` cung cấp kết nối, tuổi và trường BMS. `joint_states` ánh xạ nhóm index và chỉ xuất những joint có dữ liệu, torque/velocity có thể rỗng.

## 5. Giao diện và hợp đồng dữ liệu

| Interface đo trong E03 | Quan sát trong 12 s | Ý nghĩa |
| --- | --- | --- |
| `/lowstate` | ~481,7 Hz | Dữ liệu robot thô đã ghi |
| `/lf/lowstate` | ~20,3 Hz | Nhánh tần số thấp đã ghi |
| `/dog_odom` | ~50,8 Hz | Odometry mẫu trong capture |

## 6. Cấu hình

| Parameter | Giá trị | Tác động |
| --- | --- | --- |
| MCP battery low | SOC dưới 20 theo code | Cảnh báo tool, cần đánh giá pin theo tải |
| Joint count công bố | Tối đa 29 | Hợp đồng dashboard, không phải số index raw |

## 7. Cài đặt và thực thi

Dùng viewer dashboard và dữ liệu bag cũ để kiểm tra schema. Khi bàn giao tách việc xem chỉ số khỏi chức năng điều khiển. Xác nhận provenance của timestamp và field mask nguồn.

## 8. Luồng vận hành

Đọc status, kiểm tra age/connected, đối chiếu ràng buộc mẫu theo nhóm và ghi rõ missing. Hạ mức tin cậy khi dữ liệu timestamp khác nguồn.

## 9. Kiểm thử và kiểm chứng

E03 chỉ có snapshot feedback. Một capture riêng không có mẫu Dex3 và pose FoundationPose, vì vậy không suy diễn đồng bộ với lệnh approach.

## 10. Xử lý sự cố

| Hiện tượng | Chẩn đoán | Hướng xử lý |
| --- | --- | --- |
| Field trống | So sánh publisher và schema | Gắn trạng thái unavailable |
| UI đứng số | So sánh timestamp lặp và stale | Khoanh transport/server trước UI |

## 11. Hạn chế và phát triển

Thermal thresholds firmware, thời gian pin theo nhiệm vụ, chỉ số motor dưới tải và correlation giữa lệnh với phản hồi còn cần đo.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Hệ thống quan sát hợp nhất mẫu trạng thái từ G1 và Jetson. Phân tích giữ nguyên provenance và giới hạn từng cửa sổ lấy mẫu, cho phép kiểm tra tính sẵn có mà không suy ra kết quả vận động.

## Trace cache, trạng thái thiếu và cấu hình đọc

`sensors.start_reader` cấp callback LowState và xây cache liên quan joint/IMU. `get_latest` là biên snapshot. `battery._on_bms` có đường decode riêng và `get_battery` chuẩn hóa các trường tuổi, kết nối và lỗi. Dữ liệu thô có thể có hơn 29 motor indices. Quan sát group MCP dùng tập joint có tên, cắt array theo nguồn sẵn có và giữ null cho những trường thiếu. Vì vậy một phép đo robot cần giữ ít nhất `source`, `sample timestamp`, `arrival timestamp`, `age`, `index mapping` và mode lỗi. [Sensors](../../web_dashboard/backend/drivers/sensors.py#L360) · [BMS](../../web_dashboard/backend/drivers/battery.py#L161).

Không diễn giải nil temperature hoặc connected=false thành nhiệt độ bình thường hay pin đầy. Full thermal/battery acceptance phải lấy firmware scheme và sensor labels. Tần suất theo E03 là mẫu historical, không phải cam kết trực tiếp cho UI. Xác minh dropout, rate jitter và out-of-order ở capture trước benchmark liên quan hardware.

## 13. Tham chiếu và truy xuất

- [`web_dashboard/backend/drivers/sensors.py`](../../web_dashboard/backend/drivers/sensors.py)
- [`web_dashboard/backend/drivers/battery.py`](../../web_dashboard/backend/drivers/battery.py)
- [`web_dashboard/backend/drivers/odometry.py`](../../web_dashboard/backend/drivers/odometry.py)
- [`web_dashboard/backend/drivers/system_monitor.py`](../../web_dashboard/backend/drivers/system_monitor.py)
- [`web_dashboard/backend/xiaozhi/mcp/registry.py`](../../web_dashboard/backend/xiaozhi/mcp/registry.py)
- [`g1_paper_experiments/experiment_data_g1_2026-10-23/PDF_MEASURED_RESULTS_2026-10-23.md`](../../g1_paper_experiments/experiment_data_g1_2026-10-23/PDF_MEASURED_RESULTS_2026-10-23.md)
