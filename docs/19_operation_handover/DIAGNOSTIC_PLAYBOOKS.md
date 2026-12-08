# Playbook kiểm tra theo đường dữ liệu

> Cập nhật 2026-12-08 · OPS-TEST-V2 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · Quan sát an toàn trước · mục live cần phê duyệt

Bắt đầu ở môi trường cho phép, đọc tài liệu và log/fixture đã có. Một thao tác tạo DDS participant hoặc thay đổi lifecycle, map, sensor owner hoặc nguồn robot cần người phụ trách đồng ý, kể cả khi mục tiêu chỉ chẩn đoán. Thứ tự kiểm gồm transport, freshness, consumer readiness, quyền và feedback.

| Tình huống | Input/prerequisite | Quan sát và expected | Dừng và hướng xử lý |
| --- | --- | --- | --- |
| Chuẩn bị môi trường | Revision và file manifests | Đọc phiên bản từ lockfiles, package manifests và build identifiers đã ghi | ABI/assets thiếu thì staging BLOCKED |
| Kết nối robot | Profile role và lịch sử LowState | So age, interface profile đã redact, session, status cache | Không dùng lệnh vận động để ping; mất state giữ stop |
| ROS 2 | Launch, overlay, E01 và schema | Đối chiếu remaps và package catalog trước quan sát runtime được duyệt | Lifecycle chưa rõ thì không activate để kiểm |
| LiDAR | Cloud raw/filtered cùng capture | Field XYZ, frame, clock và polygon; normalized stamp khác nguồn | Frame sai hoặc che khuất thì dừng bài thử navigation |
| Camera | E02 và traffic/status được phép | Stamp, CameraInfo, depth encoding, shape, producer ownership | Hai owner/USB reconnect thì phân lớp lỗi trước mở thêm process |
| Detector/pose | Input capture, model ID và diagnostic | Frame ID ghép, mask/depth, status valid, chuyển reacquire | Không gửi pose cũ tới IK |
| Nav | Map revision, pose và action traces | Frame/origin, TF, planner, costmap, mux/guard và bridge | Chặn goal khi TF hoặc geometry chưa được xác nhận |
| IK | Pose source/camera-body, size mesh, mode | Kiểm solver residual, q bounds, frame và clearance trong preview | Nghiệm hiện diện không đủ để apply |
| Dashboard | Browser và authorized profile | Kiểm origin, route, session và freshness, không ghi credentials | Snapshot stale xem nguồn callback, không restart tùy ý |
| Scenario | Graph version và sandbox fixtures | Xem node ID, validate, error và stopping status | Không chạy graph mới khi worker cũ/robot chưa xác nhận dừng |
| Xiaozhi demo | Profile được duyệt, consent audio và fact sources | READY, input/output mode, wake, MCP allowlist và response metadata | Mất quyền/nhầm mode thì đóng phiên demo theo operator |
| Box demo | Map, tải mẫu, người giám sát và phương án dừng | Bắt đầu capture/dry-run; chốt stance/holding/placement riêng nếu được phép chạy thật | Dừng khi thiếu điều kiện vật lý hoặc hệ chưa báo ready |
| Thu log lỗi | Trial ID, cửa sổ và quyền dữ liệu | Giữ stamp/source IDs, process/profile, errors và raw path | Redact auth/nội bộ trước gửi. Dữ liệu lớn chỉ tham chiếu |
| Restore | Đích staging, backup hash, owner approved | Đối chiếu schema, frame, asset/hash; xác nhận rollback | Không overwrite unit live trong khi đang chẩn đoán |

[Evidence register](../16_testing_validation/EXPERIMENT_REGISTER.md) · [Known issues](KNOWN_ISSUES.md) · [Safety](../15_safety_reliability/SAFETY_ARCHITECTURE.md).
