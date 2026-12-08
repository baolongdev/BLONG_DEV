# Định nghĩa metric và kế hoạch đánh giá

> Cập nhật 2026-12-08 · TEST-04 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · PROPOSED · không thực thi thử nghiệm

## Thiết kế thống kê và timestamp

Đơn vị phân tích là scene, phiên hoặc trial độc lập đã định nghĩa từ trước. Với tỷ lệ, báo count/denominator và khoảng tin cậy theo đơn vị độc lập. Cỡ mẫu cần căn cứ variance/ICC quan sát trong pilot, độ chính xác khoảng tin cậy hoặc effect size phù hợp mục tiêu, cùng sampling protocol. Với nhiều frame cùng cảnh, có thể bootstrap theo cụm phiên thay vì frame độc lập. Chia train/tune/evaluation theo setup/scene, chốt tiêu chí trước xem test. Đồng bộ source clock và mốc quan sát, dự phòng trường hợp missing/timeout/dropout. Báo cả failed attempts, eligible trials và exclusions.

## Perception

| Metric | Định nghĩa / đơn vị | Ground truth và cách đo | Giới hạn |
| --- | --- | --- | --- |
| Precision/recall | TP/(TP+FP), TP/(TP+FN), với lớp và threshold IoU cố định | Annotation bbox/mask độc lập theo scene, tránh trùng frame | Kích thước và threshold ảnh hưởng mẫu hợp lệ |
| IoU | diện tích giao / hợp | Mask annotate đối chứng, giữ đúng projection | E02 YOLO/CAD IoU là consistency, không phải precision |
| Translation / rotation error | Norm chênh t, m. Góc từ trace của rotation relative, rad hoặc deg | Reference nguồn độc lập và pose object đồng stamp, chọn symmetry convention | Bất định reference và mounting phải ghi |
| Độ phân tán pose | Std/cov t và geodesic dispersion quanh medoid | Cảnh tĩnh có window, unique source frames | Không đo bias tuyệt đối |
| Tracking availability | valid unique source frames / eligible observed frames, và tỷ lệ valid time | Side log giữ visibility/occlusion, timestamps và ordering | Công bố chính sách cho missing frame và false reacquire |
| Latency | p50/p95 theo ms, từng mốc cặp stamp, compute, publish, receive, command | Trace worker/consumer cùng clock hoặc clock alignment, record unique ID | Component latency không thay được end-to-end |

## Navigation và manipulation

| Metric | Định nghĩa | Thiết bị/ground truth | Giới hạn |
| --- | --- | --- | --- |
| Nav completion, recovery/obstacle failures | Goals kết thúc đạt tiêu chí / goals đủ điều kiện, retries và failures theo trial | TF/action trace và reference pose độc lập | Success status không xác nhận sai số cơ khí |
| Final pose và localization error | XYZ/XY m, heading wrap rad/deg sau settle | Survey mốc map, tracker ngoài, cùng frame | Cần so nhiều map/lượt và profile tải |
| Path length và duration | Tổng segment trên path đo theo m, s từ start đến completion hoặc timeout | Time-aligned pose và event trace | Plan length khác distance thực |
| IK convergence | Nghiệm qua constraints / targets hợp lệ | Record đúng transform/seed/limits và target cả hai tay | Solver residual không phải physical accuracy |
| Endpoint và repeatability | Sai số palm XYZ/orientation từ reference, dispersion qua lượt độc lập | Tool metrology, mốc palm, tải và trạng thái robot | Gap 1D đến thùng không phải 3D endpoint error |
| Grasp/lift/place | Ba outcome độc lập, denominator gồm bước đủ điều kiện | Contact/holding, lift clearance, pose placement do độc lập xác nhận | Relay ON và pose ready không chứng minh holding |
| Cycle time/intervention | Mốc actor/driver từng bước, tỷ lệ can thiệp operator | Synchronized event log, stage stop reason | Phân biệt planned confirmation với rescue |

## Pin, nhiệt và độ bền

Đo endurance theo SOC đầu/cuối và tải được định nghĩa, đơn vị phút hoặc giờ. Log current/voltage, nhiệt độ actuator °C và điều kiện môi trường. Duty cycle là thời gian thực thi workload / cửa sổ quan sát. Ghi vector q mục tiêu, q measured, RMS/p95 theo joint theo thời gian đồng bộ và tải. Số lượt dựa trên variance giữa robot, cell condition, nhiệt và loại tác vụ. Không sử dụng dải báo miệng 30–45 phút hoặc 1,5–2 giờ như specification nghiệm thu. Giới hạn nhiệt và điều kiện stop do người phụ trách developer/nhà sản xuất cấp.

## Voice và MCP

Đo WER = (S+D+I)/N theo transcript chuẩn và ngôn ngữ. Trên bộ câu hỏi đã duyệt, đánh giá factual correctness/provenance, task conversation success, false wake/missed wake, reconnect và tool result đúng nguồn theo count. Tách physical mic và browser, evaluate noise/room/speaker và mode. Audio quality có thể đo clipping, dropout và đánh giá nghe theo protocol đã chốt. Đo latency từ capture đến STT, từ request đến first TTS frame, rồi đến phát âm thật bằng marker âm thanh độc lập. Kiểm MCP với known snapshots theo freshness/missing, invalid input, allowlist và profile mismatch. Ground truth về câu trả lời thương hiệu cần record public source và thời điểm áp dụng.

[Experiment Register](EXPERIMENT_REGISTER.md) · [Phạm vi an toàn](../15_safety_reliability/SAFETY_ARCHITECTURE.md).
