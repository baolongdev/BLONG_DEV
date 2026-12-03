# Camera reconnected 001 — G1 stationary RGB-D / FoundationPose pilot

**Thời gian:** 23/10/2026, 09:55:46–09:56:17 (Asia/Saigon). **Thời lượng rosbag:** 31,092 s. **Loại test:** quan sát tĩnh, không điều khiển tay/thân. Đây là một recording/pilot, không phải một trial B0–B4 và không được cộng 112 source frame thành 112 trial độc lập.

## Điều kiện và thao tác

- D435i serial `242322075905` đã xuất hiện lại trên USB. `/camera/aligned/status` báo `streaming aligned RGB-D`, `camera_active=true`, 640×480, khoảng 15 fps tại preflight, color/depth native timestamp chênh khoảng 0,122 ms tại lần đọc status đó. CameraInfo hiện tại: `fx=605,281`, `fy=605,191`, `cx=306,229`, `cy=252,194` px; distortion `plumb_bob` với 5 hệ số bằng 0. [Bản ghi CameraInfo và thời gian callback](camera_latency/camera_latency_summary.json).
- Ảnh [preflight_rgb.png](preflight_rgb.png) và [rgb_after_clear.png](rgb_after_clear.png) đều thấy phần lớn thùng Heineken và tag ID 0 trên mặt trước. Ảnh sau vẫn có một phần người ở mép trái phía dưới, không che tag; vì vậy không gắn nhãn đây là cảnh `clear` được kiểm soát hoàn toàn cho tập đánh giá chính. Người vận hành xác nhận thùng/G1 đứng yên khi ghi.
- Tag 36h11 ID 0, cạnh đen 130 mm, thùng 355×235×145 mm. Reference node dùng [cấu hình tag-to-box](../../experiment_contract_g1_2026-09-25/reference_setup/reference_tag_box_front.yaml), giả định tag nằm phẳng và giữa mặt 355×145 mm. Reference này và FoundationPose dùng **cùng D435i**, nên chỉ là same-camera disagreement, không phải independent-sensor ground truth.
- Preflight reference 8 s: 48/48 status `valid=true/OK`; median cạnh tag nhỏ nhất 89,56 px; median reprojection error 0,585 px. [Timeline/summary](reference_preflight/).
- FoundationPose đang ở `tracking`, pose valid trước ghi. Tôi không gửi lệnh khởi động/tắt FoundationPose; chỉ mở node reference, ghi bag và dừng node reference sau khi xong. Không gửi lệnh chuyển động nào.

## Dữ liệu và phép tính

[Rosbag](rosbag/) gồm 6.229 messages, 117,9 MiB, có compressed RGB, aligned depth, CameraInfo, camera status, FoundationPose pose/status, reference status, odometry, lệnh vận tốc an toàn và safety status. `/lf/lowstate` **không được rosbag ghi** vì trên hệ thống cùng tên topic có hai ROS message types; feedback khớp đã được thu riêng trong [static_feedback_001](../read_only_preflight/static_feedback_001/). Source-time reanalysis dùng nearest RGB source timestamp, ngưỡng ghép đã định 33 ms, không nội suy; [script ghép](../../exports/paper_requested_data_2026-10-21/02_model_evaluation/pilot_reference_package/scripts/analyze_source_time.py), [113 dòng ghép gốc](source_time_analysis/source_time_pairs.csv), [script loại bản ghi trùng](../../tools/deduplicate_source_pairs.py) và [112 source frame duy nhất](source_time_analysis/source_time_pairs_unique.csv) được giữ kèm. Dòng duplicate có cùng payload/source ID, khác bag-record time; chọn lần ghi đầu.

| Chỉ tiêu | Kết quả |
|---|---:|
| FoundationPose pose valid ghi trong bag | 114 |
| Reference status valid/OK | 181/181 |
| Cặp pose–reference qua quy tắc 33 ms | 113 dòng; **112 source frame duy nhất**, tất cả ghép đúng source timestamp |
| Pose bị loại khỏi ghép | 1, source skew >33 ms |
| Sai khác tâm thùng trên 112 source frame (mean / median / p95) | 7,41 / 7,05 / 8,67 mm |
| Sai khác hướng identity-only trên 112 source frame (mean / median / p95) | 1,61 / 1,61 / 1,95° |
| YOLO/CAD IoU trên cặp ghép (mean) | 0,788 |
| RGB source → FP bag-record (median / p95, 112 frame) | 577,11 / 697,24 ms |
| RGB source → reference bag-record (median / p95, 112 frame) | 124,50 / 141,58 ms |

Các giá trị pose disagreement là mức lệch giữa hai thuật toán trong **một cảnh**, không phải sai số tuyệt đối hoặc độ tin cậy đã hiệu chuẩn. [Summary duy nhất theo source frame](source_time_analysis/source_time_unique_summary.json) là nguồn của bảng trên. Source-to-bag-record delay không phải inference runtime, full decision-cycle latency hay pose age tại lúc command. Trong bag có 181 RGB compressed frames và 180 depth frames trên 31 s; preflight ~15 fps là status tức thời, không được thay cho tốc độ ghi thực tế.

Đo camera riêng ngay sau bag, không cùng cửa sổ vật lý của bảng pose: 60 frame trong 10,036 s (5,98 frame/s nhận tại probe); source→callback median/p95 = **100,92/111,88 ms**. Worker timing từ 113 source ID FoundationPose duy nhất trong bag (kể cả một pose không ghép được reference), median/p95 theo nearest-rank: `cycle_compute_ms` **267,74/342,73 ms**, YOLO inference **58,89/87,37 ms**, tracking inference **178,99/255,20 ms**. Các số này vẫn không phải full decision cycle hay validation runtime.

## Kiểm tra không chuyển động và safety

- [motion_safety_summary.json](motion_safety_summary.json): 622/622 `/cmd_vel_safe` có vận tốc bằng 0. Odom `/dog_odom` 1.585 mẫu, độ dời lớn nhất so với mẫu đầu 1,061 mm và độ dời đầu–cuối 0,507 mm; odom không phải thước đo độc lập chứng minh bất động vật lý.
- Trong bag, `velocity_guard.ready=false` vì `localization_adapter: waiting for SLAM localization` (622 mẫu); `localization_adapter.ready=false` cùng lý do (621). `robot_interface`, `body_tf`, `cloud_filter` báo healthy trong cửa sổ này. **Không thử di chuyển** và không bypass guard.
- Node reference được dừng sau ghi. FoundationPose đã tracking trước khi tôi ghi và không bị tôi thay đổi trạng thái.

## Dùng cho paper và phần còn thiếu

Recording này dùng được để bổ sung **pilot same-camera pose disagreement** và độ trễ source-to-record cho một cảnh mới. Không dùng để điền Table III B0–B4, Table IV acquisition cost/views/travel, held-out uncertainty coverage, per-palm endpoint error, 30 mm/10°/1 s compliance, hoặc command-time pose age. Muốn các chỉ tiêu đó vẫn cần đúng executable policies, dữ liệu từng physical trial, model/reference split và safety/localization sẵn sàng.
