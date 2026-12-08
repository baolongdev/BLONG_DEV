# Chẩn đoán theo chuỗi phụ thuộc

> Cập nhật 2026-12-08 · OPS-DIAG · Revision `290c1b0fc1d32f7da332255745079185e215e235` · IMPLEMENTED

| Triệu chứng | Nguồn có thể | Đọc quan sát | Bước kiểm tiếp theo |
| --- | --- | --- | --- |
| Browser hiện offline | Proxy/origin, phiên, stale DDS | Xem error route, thời timestamp, state server | Chốt UI/backend/transport trước restart |
| RGB đến nhưng thiếu depth | USB, QoS, demand hoặc profile | Camera status, stamp, encoding, owner | So dữ liệu E02. Tránh hai tiến trình mở camera |
| Tracker invalid | Mask, mesh scale, K, độ mới nguồn | Dashboard status và debug đã ghi | Kiểm pose/camera khi đứng yên |
| Goal bị chặn | Frame/TF, latch, mux, payload, costmap | Kiểm health và goal status, E06/E09 | Giữ dừng tới khi định vị và clearance hợp lệ |
| Arm preview sai | Bounds hoặc mapping frame/tool | Đối chiếu q, FK và URDF offline | Hiệu chuẩn holdout theo CAL-01 |
| Vacuum UNK | Timeout, relay JSON, profile | Đọc xác nhận driver và nguồn thiết bị | Operator xác minh giữ tải vật lý |
| Kịch bản dừng | Validation hoặc một block lỗi | Xem block ID, error code, driver ack | Làm rõ hậu quả vật lý trước chạy lại |
| Xiaozhi không READY | OTA/activation/hello/codec | Bảng kết quả verify, kiểm profile đã redact | Xem [troubleshooting Xiaozhi](../13_xiaozhi_ai/TROUBLESHOOTING.md) |

Guide đề xuất chẩn đoán read-only trước khi tác động. [Tiêu chí an toàn](../15_safety_reliability/SAFETY_ARCHITECTURE.md) và [trạng thái hệ thống](../SYSTEM_STATUS.md).
