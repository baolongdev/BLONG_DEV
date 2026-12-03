# Tổng hợp số liệu thực nghiệm hiện có cho bản PDF

**Ngày tổng hợp:** 23/10/2026  
**Phạm vi:** các log, bảng và số đo đang có trong workspace; không điền số giả định.  
**Cách đọc:** “có log” nghĩa là có dữ liệu/script để kiểm tra lại; “operator-reported” là số bạn đã xác nhận nhưng không còn log từng trial; “diagnostic” không được dùng làm claim định lượng tương ứng trong paper.

## Tóm tắt có thể đưa vào bản thảo

1. Có các pilot FoundationPose–AprilTag đồng bộ theo source timestamp trong một số cảnh tĩnh/che khuất. AprilTag chạy trên cùng D435i, do đó các số dưới đây là **same-camera pose disagreement**, không phải ground-truth accuracy hay calibrated uncertainty.
2. Có một sequence recovery cho thấy FoundationPose từng reacquire nhưng pose sai lớn so với AprilTag cùng camera: khoảng 81.6 mm và 179.45° raw (88.41° sau symmetry metric được script áp dụng). Đây là một failure observation, không phải tỉ lệ lỗi trên nhiều trial.
3. Có 92 source-frame FoundationPose sample tracking liên tục trong capture 23/10; static camera-frame dispersion được đo, nhưng không có reference pose trong capture đó.
4. Có số B0–B4 **operator-reported**: 460/496 lượt được xác nhận bằng quan sát đạt pre-grasp hai tay. Chưa có per-trial log, điều kiện, timing hoặc sai số tay để xác minh/điều chỉnh.
5. Có một lần live IK/approach pilot với khe hở đo bằng thước trái 12 mm, phải 8 mm. Đây không phải sai số palm 3D và không phải trial B0–B4.
6. Chưa có số hợp lệ cho held-out uncertainty coverage, active-sensing benefit/ablation, full decision-to-command latency, hoặc grasp/lift success.

## A. Kết quả B0–B4 do operator cung cấp — không có raw trial ledger

Bạn xác nhận mỗi mẫu số gồm các lượt đã thực hiện approach; policy tự authorize tất cả; thành công nghĩa là **quan sát thấy cả hai tay đến pre-grasp**. Các file thô từng lượt hiện không có trong workspace. Tỉ lệ dưới đây tính trực tiếp từ tử/mẫu đã cung cấp.

| Method | Thành công / tổng lượt | Tỉ lệ | Chưa hoàn thành sau authorize | Trạng thái bằng chứng |
|---|---:|---:|---:|---|
| B0 | 111 / 117 | 94.87% | 6 | Operator-reported aggregate |
| B1 | 95 / 102 | 93.14% | 7 | Operator-reported aggregate |
| B2 | 89 / 97 | 91.75% | 8 | Operator-reported aggregate |
| B3 | 80 / 86 | 93.02% | 6 | Operator-reported aggregate |
| B4 | 85 / 94 | 90.43% | 9 | Operator-reported aggregate |
| **Gộp** | **460 / 496** | **92.74%** | **36** | Không thay thế dữ liệu từng trial |

Theo định nghĩa vận hành trên, các lượt chưa hoàn thành / authorize là 5.13%, 6.86%, 8.25%, 6.98%, 9.57% lần lượt cho B0–B4. Vì tất cả mẫu số đều đã authorize và approach, không có số lượt từ chối trong các mẫu số được báo. Không biết các lượt lỗi nào từng bị bỏ qua trước khi chốt aggregate; cũng chưa truy được commit/config đã chạy.

Chênh lệch thô B4−B2 = −1.33 điểm phần trăm; B4−B3 = −2.60 điểm phần trăm; B4−B0 = −4.45 điểm phần trăm. Đây không phải matched/condition-adjusted effect và không chứng minh B4 ưu thế. Không có timestamp, failure reason, condition, body travel, operator intervention, per-palm error hoặc thời gian giữ tư thế. Vì vậy chỉ có thể ghi là **descriptive operator-reported visual completion**, không được diễn đạt như đã qua ngưỡng định lượng 30 mm / 10° / 1 s trong PDF.

Nguồn: [OPERATOR_AGGREGATE_B0_B4_2026-10-21.md](../exports/OPERATOR_AGGREGATE_B0_B4_2026-10-21.md), machine-readable aggregate: `../exports/B0_B4_AGGREGATE_OPERATOR_REPORTED_2026-10-21.csv`.

## B. FoundationPose–AprilTag pose disagreement (pilot, cùng D435i)

Pairing lấy source timestamp RGB, không nội suy, ngưỡng skew 33 ms. Các frame trong cùng một lần đặt vật tương quan mạnh; **n là số frame ghép, không phải số trial độc lập**.

| Capture/phase | Cặp frame | Translation error median / p95 | Rotation error median / p95 | Ghi chú |
|---|---:|---:|---:|---|
| S006 static, 20/10 | 121 | 7.97 / 9.10 mm | 1.32 / 1.55° | Same-camera; 121/121 ghép đúng source ID |
| S007 static gần biên ảnh, 20/10 | 112 | 6.66 / 7.01 mm | 1.06 / 1.09° | Tag và phần lớn hộp thấy được; cạnh trên hơi bị crop |
| R001 baseline trước che mạnh | 104 cặp trong source-time summary | 8.94 / 9.83 mm | 0.96 / 1.12° | Same-camera |
| R001 che mạnh | 2 cặp trong source-time summary | 89.20 / 104.49 mm | 90.49 / 169.45° raw | Cực ít cặp; không khái quát hóa phase |
| R001 recovery | 27 cặp trong source-time summary | 81.61 / 82.90 mm | 179.45 / 179.64° raw; 88.41 / 88.79° symmetry-adjusted | False reacquisition observation |
| R002 baseline | 294 | 8.08 / 9.36 mm | 1.22 / 1.32° | Phase theo chat marker, marker không hardware-sync |
| R002 che mạnh | 21 | 7.52 / 8.65 mm | 1.85 / 2.00° | Không đủ để kết luận hiệu năng dưới occlusion nói chung |
| R002 sau bỏ che | 175 | 8.95 / 9.96 mm | 1.64 / 1.93° | Reference center dịch khoảng 16.37 mm giữa các cửa sổ chọn; nguyên nhân chưa rõ |
| 23/10 camera_reconnected_001 | 112 source frame duy nhất | 7.05 / 8.67 mm | 1.61 / 1.95° | Mean translation 7.41 mm, mean rotation 1.61°; cùng camera |

Rotation S006/S007/R002 là task-aware/identity-only trong các script tương ứng; R001 bảng trên nêu cả raw và symmetry-adjusted vì recovery quay gần 180°. Không gộp các metric qua script/phiên bản khác nhau thành một phân phối thống kê chung.

### Ý nghĩa của R001 và R002

- **R001:** sau một status reacquisition, FoundationPose còn lệch với same-camera AprilTag khoảng 81.6 mm và gần 180° raw. Đây là ví dụ hệ thống có thể báo tracking lại nhưng pose chưa đúng; không chứng minh false reacquisition rate.
- **R002:** có chuỗi baseline/che/recovery với các sai khác như bảng. Chat marker được gửi trễ so với thao tác thật; một khoảng invalid dài khoảng 131.34 s kết thúc trước marker bỏ che khoảng 4.30 s. Vì vậy không dùng 0.285 s trong JSON như recovery latency vật lý.

Nguồn chi tiết: S006 [TRIAL.md](../exports/paper_requested_data_2026-10-21/02_model_evaluation/pilot_reference_package/S006/TRIAL.md), R002 [TRIAL.md](../exports/paper_requested_data_2026-10-21/02_model_evaluation/pilot_reference_package/R002/TRIAL.md), R001 [phase_summary.json](../exports/paper_requested_data_2026-10-21/02_model_evaluation/pilot_reference_package/R001_false_reacquisition/phase_summary.json), source-time JSON/CSVs cùng thư mục; S007 [TRIAL.md](../experiment_data_g1_2026-10-20/pilot_static_007_2026-10-20/TRIAL.md); 23/10 [camera_reconnected_001/TRIAL.md](camera_reconnected_001/TRIAL.md).

## C. RGB-D, FoundationPose và runtime quan sát được

### Camera reconnect pilot, 23/10

- D435i serial `242322075905`, aligned RGB-D 640×480; CameraInfo `fx=605.281`, `fy=605.191`, `cx=306.229`, `cy=252.194` px; distortion `plumb_bob`, 5 hệ số 0.
- Bag 31.092 s, 6,229 messages, 117.9 MiB. Có 114 pose-valid FoundationPose records; 112 source frames được ghép với AprilTag cùng source frame, 1 pose bị loại do source skew >33 ms.
- Trong 112 cặp: mean/median/p95 translation disagreement = 7.41/7.05/8.67 mm; mean/median/p95 identity-only rotation = 1.61/1.61/1.95°.
- FP source→bag-record median/p95 577.11/697.24 ms; AprilTag source→bag-record 124.50/141.58 ms. Riêng camera callback (60 frames/10.036 s) source→callback 100.92/111.88 ms.
- Worker `cycle_compute_ms` median/p95 267.74/342.73 ms (113 source IDs). Đây là worker timing, không gồm decision/policy/validation/command.
- Bag có 181 RGB compressed và 180 depth trên ~31 s; đây là tốc độ record của bag, không thay cho publisher FPS.
- `/cmd_vel_safe` 622/622 mẫu bằng 0; odometry displacement tối đa 1.061 mm, đầu-cuối 0.507 mm. Odometry không phải dụng cụ đo bất động vật lý độc lập.
- Cảnh có người một phần ở mép trái phía dưới; ghi là static pilot, không phải controlled clear-condition evaluation.

### Capture tĩnh FoundationPose, 23/10

- 34.485 s; 92 source frame duy nhất, 92/92 `pose_valid`, tracking 100%, RGB/depth source frame IDs khớp 92/92.
- `cycle_compute_ms` median/p95 363.348/450.604 ms; source→bag-record 53.436/101.068 ms.
- Health median: visibility 1.000, depth coverage 0.983, YOLO/CAD IoU 0.739, confidence 0.818, status pose age 0 ms, pipeline FPS 2.759.
- Camera-frame translation population std X/Y/Z = 7.01/1.17/1.95 mm; rotation dispersion từ SO(3) medoid median/p95 = 1.286/2.631°.
- Không có independent reference pose trong capture này: đây chỉ là repeatability/dispersion trong một cảnh tĩnh, không phải accuracy hay calibration.

### Runtime lịch sử và robot feedback

- Log worker 21/10: 30 RGB source frame duy nhất sau khi loại 1 dòng duplicate/timestamp không hợp lệ. `cycle_compute_ms` median/p95 430.947/590.509 ms; YOLO 74.115/122.828 ms; tracker 298.811/449.418 ms; FPS 2.282/2.410 Hz.
- Live status 23/10 (15 s, 34 frame): `cycle_compute_ms` 456.084/569.509 ms; YOLO 76.209/126.757 ms; tracker 330.665/459.848 ms. Đây là lần đọc khác, không gộp với capture 34.485 s ở trên.
- Feedback 12 s: `/lowstate` 5,780 thông điệp (~481.7 Hz), `/lf/lowstate` 244 (~20.3 Hz), `/dog_odom` 610 (~50.8 Hz). Static capture 10.003 s: 106 LowState IMU samples, 3,710 motor rows/35 indices, 170 odometry rows, 29 named joints có 106 mẫu/khớp; 0 FoundationPose pose và 0 Dex3 feedback rows trong cửa sổ đó. Đây là preflight hardware/feedback, không phải đồng bộ với command approach.
- **Chưa đo được:** full decision-cycle latency, per-block policy/IK validation runtime, pose age tại command, validation sample count, CPU/GPU placement trong trial. Source→bag-record không thể thay các chỉ số này.

Nguồn: [RGBD_SYNC_AND_TRACKING_2026-10-23.md](RGBD_SYNC_AND_TRACKING_2026-10-23.md), [LIVE_RUNTIME_CHECK_2026-10-23.md](LIVE_RUNTIME_CHECK_2026-10-23.md), [ROBOT_TEST_AND_PAPER_GAPS_2026-10-23.md](ROBOT_TEST_AND_PAPER_GAPS_2026-10-23.md), raw summary/CSV/rosbag được liên kết tại các báo cáo.

## D. Calibration camera–body / vị trí hộp

Các số operator-survey ban đầu (trục trước/trái/lên, m): CAL01 `(0.620,+0.050,0.850)`, CAL02 `(0.750,+0.020,0.825)`, CAL03 `(0.800,+0.020,0.830)`. CAL01 sai số thước ước lượng ±10 mm; yaw được căn bằng mắt, không survey góc. CAL02–03 được đo trực tiếp lại. Robot/camera báo đứng yên, tag cố định trên cùng mặt thùng.

- CAL01 chiếu sang CAL02 dự đoán `(0.676,+0.059,0.848)` m, lệch khoảng **86.8 mm** so với tọa độ đo CAL02.
- Dịch CAL02→CAL03 dự kiến 50 mm ra xa: tag pose suy ra `( +59.4, −7.5, +6.1 )` mm; lệch 13.5 mm so với chuyển động ngang 50 mm, hoặc 12.1 mm so với thay đổi tâm đo lại `( +50, 0, +5 )` mm. Yaw suy ra thay đổi 2.92° dù dự định không xoay.
- Hai fit candidate từ CAL01/CAL02 chênh 133.21 mm và 5.19°. Candidate diagnostic khi giữ CAL03 làm holdout có translation residual median/p95 31.56 mm; candidate không deploy.
- CAL05 vị trí mới operator đo `(0.640,−0.050,0.826)` m, ±10 mm, yaw chưa survey. Fit trên CAL02/CAL03 kiểm tra CAL05: translation residual median/p95 17.04/17.29 mm; capture ghép timestamp sửa có 15.33/17.29 mm trên 88 correlated frames. Kết quả vẫn `candidate_unvalidated`, không deploy TF/config.
- Kết luận: dữ liệu này chẩn đoán phép đo/extrinsic còn bất nhất. Chưa xác nhận được extrinsic 6-DoF cho dùng làm reference hoặc authorize tay; không claim camera calibration chính xác từ đây.

Nguồn: [CALIBRATION_REVIEW.md](../exports/report_evidence_2026-10-21/source/calibration/CALIBRATION_REVIEW.md), [CAL05_SPATIAL_HOLDOUT_REVIEW.md](../exports/report_evidence_2026-10-21/source/calibration/CAL05_SPATIAL_HOLDOUT_REVIEW.md). CAL04_REPEAT không phải vị trí holdout mới.

## E. Alignment/IK và số đo tay thực tế ngày 23/10

### Dry-run và IK checks (không tính là approach thành công)

- SLAM mapping sau khi bật phát ~9.97 Hz; localization adapter và velocity guard healthy, TF fresh. Nav2 action/costmap/lifecycle chưa sẵn sàng ở lần kiểm tra đó. Alignment `dry_run` đề xuất `yaw_right` hoặc `right` tùy lần chạy, nhưng `primitives_executed=0`; không có lệnh thân.
- Offline/live IK preflight có nhiều lần reject; residuals là sai lệch của model/target solver, không phải đo sai số vật lý. Một số phép tính sau fix dimension/upright orientation pass trong IK nhưng **không gửi joint target**; không tính approach.
- `g1_grasp_alignment` hiện chạy `dry_run=true`, `enable_motion_output=false`; không triển khai policy B0–B4.

### Một live bimanual IK pre-grasp pilot

- Trial `IK40MM-START-002`, gate position 40 mm, orientation 40°, từ start posture.
- FoundationPose status lúc pretrial: tracking, pose valid, age 0 ms; visibility 0.988, depth coverage 0.945. Detector bbox không có (`confidence=0`, miss streak 667); solver pose chính xác không được log atomically. `pose_seq=265` là snapshot sau dispatch, không phải solver input.
- Controller báo `goto_targets ok`, `aborted=false`; hold xong đã release controller an toàn.
- Bạn đo khe hở palm/gripper–thùng **trái 12 mm, phải 8 mm**. Bề mặt đặt thước chưa được mô tả chính xác, nên giữ như physical gap measurement, không chuyển thành palm-target XYZ error.
- Không grasp/lift; chưa ghi sai số hướng/vị trí 3D hoặc duy trì simultaneous tolerance 1 s. Đây là một exploratory hardware pre-grasp pilot ở gate nới 40/40, không gộp B0–B4.

Nguồn: [IK_GATE40MM_STARTPOSE_TRIAL_002_2026-10-23.md](IK_GATE40MM_STARTPOSE_TRIAL_002_2026-10-23.md) và CSV cùng tên; [ALIGNMENT_DRY_RUN_2026-10-23.md](ALIGNMENT_DRY_RUN_2026-10-23.md); [SLAM_RECOVERY_2026-10-23.md](SLAM_RECOVERY_2026-10-23.md).

## F. Đầu ra paper: có thể điền gì, chưa thể điền gì

| Vị trí/claim PDF | Trạng thái số liệu hiện có |
|---|---|
| Table II / pilot pose comparison | Có thể điền các same-camera disagreement S006/S007/R001/R002/camera reconnect với cảnh báo rõ về correlated samples và pseudo-reference. Không gọi absolute accuracy. |
| Table III B0–B4 | Có operator-reported aggregate counts 111/117, 95/102, 89/97, 80/86, 85/94. Chỉ mô tả visual pre-grasp, không quantitative threshold; raw trial data không có. |
| Figure 2(a), held-out uncertainty coverage | Chưa có predicted uncertainty regions, independent pose reference, calibration/test split hoặc held-out coverage. Không có số để điền. |
| Figure 2(b), authorization–failure tradeoff | Chưa có threshold sweep; aggregate chỉ là một operating point, 100% authorize theo operator report. |
| Section V-C / active sensing | Chưa có physical view action, predicted-vs-realized feasibility, matched GEOMETRIC_ACTIVE/B3/B4 ablation, fixed-pose-error ablation hay confidence-correction replay. |
| Figure 3 / B4 full sequence | Chưa có một B4 sequence nối acquisition→authorize→approach→endpoint outcome. |
| Section V-D / runtime | Có worker timings và source-to-bag-record/callback timings ở trên; chưa có end-to-end decision/command latency hoặc command-time pose age. |
| Setup/calibration | Có operator survey và diagnostic residuals, nhưng extrinsic chưa validated/deployed; palm/tool frames chưa được xác nhận. |
| Task-level grasp/lift | Chưa chạy/đo; trial IK 002 không có grasp/lift. Không claim manipulation success. |
| Failure taxonomy | Chỉ có 36 lượt chưa hoàn thành theo aggregate người vận hành; không có nguyên nhân theo trial. |

## G. File gốc chính để tái kiểm

- Paper gap inventory: [PDF_MISSING_RESULTS_2026-10-21.md](../exports/PDF_MISSING_RESULTS_2026-10-21.md)
- Operator B0–B4 aggregate: [OPERATOR_AGGREGATE_B0_B4_2026-10-21.md](../exports/OPERATOR_AGGREGATE_B0_B4_2026-10-21.md)
- Evidence index: [EVIDENCE_STATUS.csv](../exports/paper_requested_data_2026-10-21/EVIDENCE_STATUS.csv)
- Measurement runbook: [MEASUREMENT_RUNBOOK_B0_B4_2026-10-23.md](MEASUREMENT_RUNBOOK_B0_B4_2026-10-23.md)
- S006/S007/R001/R002 source-time summaries, timelines, pair CSVs, and analysis scripts are in `../exports/paper_requested_data_2026-10-21/02_model_evaluation/pilot_reference_package/` and its copied export package.
- 23/10 raw bags and CSV/JSON analysis remain under `camera_reconnected_001/` and `rgbd_tracking_capture_001_2026-10-23/`; do not treat bag frame counts as independent trials.
