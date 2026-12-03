# Kế hoạch đo đủ bằng chứng B0–B4 và các claim paper

Ngày lập: 2026-10-23. Đây là kế hoạch thực thi dựa trên code và protocol đang có, không phải kết quả thí nghiệm.

## Kết luận ngắn

Không thể thu hợp lệ toàn bộ các nhóm số liệu bằng cách chạy lại IK hiện tại. Live IK đã chứng minh một lần lệnh hai tay tới gần pre-grasp; chưa có pipeline so sánh B0–B4, reference pose độc lập, active-view planner, hoặc logger gắn `trial_id` xuyên perception–decision–arm. Các số B0–B4 do người vận hành nhớ (496 lượt gộp) chỉ là tổng hợp chưa kiểm chứng; không thể suy ra lại thời gian, lỗi từng trial, sai số từng tay hay can thiệp operator.

## Bằng chứng đã có, dùng được với phạm vi giới hạn

- `IK40MM-START-002`: một lần live bimanual IK, gate 40 mm / 40°, controller hoàn tất và được release. Người vận hành đo khe hở palm/gripper–thùng trái 12 mm, phải 8 mm. Chưa đo 3D palm-target error, chưa grasp/lift; pose sequence ghi sau dispatch chứ không phải chính xác sample solver dùng, detector bbox vắng dù FoundationPose còn tracking. Chỉ dùng như exploratory pre-grasp hardware pilot, không gộp với kết quả B0–B4 và không gọi là xác nhận độ chính xác IK.
- RGB-D/FoundationPose runtime cũ có source-to-bag-record timing; đó không phải decision-cycle latency hoặc pose age tại command.
- CAL01–CAL05 chưa đạt phép kiểm tra chuyển vị trí độc lập, nên extrinsic hiện tại không đủ làm ground truth cho calibration claim.
- Bảng pilot 60 trial và active-sensing 15 trial hiện là `planned`, không phải dữ liệu thu được.

## Thứ tự làm để mọi lượt chạy đều sinh dữ liệu tái sử dụng

### 0. Khóa mã và tạo logger thống nhất — trước khi chạy so sánh

Tạo một `trial_id` khi bắt đầu mỗi lượt, ghi cả lượt bị từ chối/thất bại, và đồng bộ event CSV với rosbag/video. Mỗi event phải có timestamp monotonic nanoseconds và ROS/source timestamp. Bắt buộc ghi các mốc:

`trial_start`, `rgbd_source`, `pose_received`, `reference_pose`, `candidate_eval_start/end`, `decision_start/end`, `authorize/reject`, `command_publish`, `command_ack`, `approach_start/end`, `grasp_start/end`, `lift_start/end`, `terminal`.

Ghi `code_commit`, dirty diff/config hash, calibration revision, method, condition, start pose, operator intervention và lý do dừng. Với mỗi command, tính `pose_age_at_command = command_monotonic_time - source_pose_monotonic_time`; không lấy age ở một API snapshot về sau. Rosbag topics tối thiểu: RGB, aligned depth, CameraInfo, pose/status/diagnostics, TF/TF_static, odometry/IMU/body, joint states, alignment state, velocity command, mux/guard/safety, arm command/feedback.

Không chạy 60 trial paper trước khi logger được thử bằng 2–3 lượt pilot và kiểm tra CSV/rosbag khớp timestamp.

### 1. Xác nhận hệ đo — trước mọi claim accuracy hoặc error cm

1. Giữ cố định mốc sàn của robot/camera và đo tâm hộp X/Y/Z cùng yaw ở ít nhất 3 vị trí; mỗi vị trí phải được khảo sát trực tiếp, không suy ra bằng cách cộng quãng dịch. Chụp ảnh thước/mốc và ghi sai số dụng cụ/người đo.
2. Đo camera–body transform bằng quy trình có nhiều tư thế/điểm kiểm chứng. Dùng một vị trí holdout không tham gia fit; tính residual tịnh tiến/quay. Với số liệu hiện có, CAL01→02 và CAL02→03 bất nhất, nên cần làm lại thay vì “chỉnh” extrinsic cho khớp một điểm.
3. Xác nhận palm frames/tool offsets bằng phép đo độc lập trên robot; ghi object-to-pre-grasp transform đã khóa. Joint FK tự nó không phải ground truth nếu tool frame chưa xác nhận.
4. Để đo pose error và uncertainty có ý nghĩa, dùng external tracker/camera độc lập, hoặc jig/khảo sát vị trí độc lập đã định lượng sai số. AprilTag trên chính camera D435i chỉ làm reference tương đối cùng camera, không phải independent reference cho claim tuyệt đối.

Đầu ra: `reference_poses.csv` (trial/sample, timestamp, frame, xyz/quaternion, reference source, uncertainty), calibration revision và báo cáo residual holdout. Tách các placement/session thành train, calibration và held-out test trước khi fit conformal mapping. Không chia frame liên tiếp của cùng một placement sang nhiều split.

### 2. Reliability / uncertainty — tập pose held-out

Tại mỗi placement/điều kiện (clear, partial occlusion, sau body adjustment), log mỗi synchronized sample: FoundationPose pose/source time, independent reference pose/time, health vector (mask IoU, depth coverage, visibility, temporal innovations, tracking/reacquisition, pose age, RGB-depth skew), body/camera pose, predicted bounds ở coverage đã khóa, và cờ authorize.

Tính từng sample: translation error, symmetry-aware rotation error theo subgroup đã khóa trước, sai lệch target trái/phải qua cùng một frozen target generator, coverage indicator và kích thước uncertainty bound. Báo coverage thực nghiệm, coverage error theo risk bin, sharpness và risk–coverage trên held-out placements. Các frame lặp trong một placement là chuỗi thời gian, không được tính thành các trial độc lập. Nếu chưa có reference độc lập, chỉ báo repeatability/reference-relative; bỏ claim “calibrated pose uncertainty”.

### 3. B0–B4 — so sánh physical per-trial

Trước hết phải nối và test các khối còn thiếu: stance candidate lattice/collision; B1 nominal simultaneous IK score; B2 fixed uncertainty samples + robust lower bound; B3 uncertainty-driven view action; B4 task-aware expected terminal-cost view action; safe robot/navigation/arm adapter; unified event logger. `bimanual_policy.py` hiện chỉ chọn từ candidates/evaluations do caller cung cấp, không tự sinh candidates, giải IK, phát lệnh hay safety-gate robot.

Một chi tiết cần khóa lại trước thu main set: paper naming B0–B4 phải map chính xác thành năm method tách biệt. Spec hiện tả B0 geo, B1 nominal, B2 robust, B3 uncertainty-driven view, B4 task-aware view; `GEOMETRIC_ACTIVE` là ablation riêng. File pilot 60 dòng lại có bốn method `GEO_REGION`, `NOMINAL_BIMANUAL`, `ROBUST_BIMANUAL`, `FULL_ACTIVE_TASK`, nên chưa đủ để đại diện riêng B3 và B4. Sửa protocol/version và trial schedule trước khi coi pilot là thiết kế cuối.

Mỗi paired block dùng cùng box placement/start pose/condition và thứ tự method được randomize. Mỗi trial chạy navigation/local observation → readiness → physical two-arm approach nếu authorized. Ghi mọi reject/timeout, không bỏ khỏi mẫu số. Tối thiểu các trường trong `trial_summary_template.csv`, cộng per-hand target errors, reason codes, command/feedback timestamps và evidence pointers. Bảng hiện có chỉ giữ một row mỗi trial; chi tiết pose/events nằm bảng phụ có cùng `trial_id`.

Kết quả per trial: authorize, attempt, simultaneous two-arm success, left/right translation+rotation error và thời gian duy trì, acquisition/approach/total time, added views, body-adjustment steps/path, failure/reject code, tracking loss/recovery, operator intervention. Thước đo gap 12/8 mm ở trial 002 có thể ở trường physical clearance riêng; không đổi nó thành 3D target error.

### 4. Active-sensing ablation

So sánh ROBUST_BIMANUAL không đổi viewpoint, GEOMETRIC_ACTIVE và task-aware active (B4) trên cùng candidate viewpoints, cùng tối đa 2 view, 10 s sensing và 0.30 m motion như protocol. Mỗi hành động ghi candidate set, lý do chọn, predicted visibility/uncertainty/feasibility trước hành động, pose/camera state sau hành động, realized change, duration và distance. Sau đó tiếp tục readiness/approach theo cùng tiêu chí. So success theo cùng time/view/motion budget; lưu cả hành động không cải thiện và trial bị từ chối.

Không có candidate/action planner hiện tại thì chỉ làm được quan sát tĩnh/replay; không được ghi là active-sensing physical result.

### 5. Runtime và task sequence — thu kèm mọi trial

Instrument monotonic timestamps tại source-frame, pose receive, start/end từng block (perception, transform, candidate eval, uncertainty validation, policy), decision, command publish/ack. Tính median/p95 theo trial/cycle: block latency, full decision-cycle latency, sensor-to-decision latency và source-pose age tại đúng command. Ghi hardware (CPU/GPU, nơi chạy từng block), số candidates/samples/validation samples. Source-to-bag-record delay báo riêng.

Với trial được authorize, lưu chuỗi ảnh/video cùng `trial_id`: initial observation → sau mỗi active view → readiness/authorization → approach start → hai tay đạt pre-grasp → grasp/lift/terminal. Task-level chỉ bật khi grasp/lift controller và success detector được xác nhận. Theo lock: hai tay contact, vật rời support ít nhất 50 mm và giữ 3 s, không operator intervention; nếu không triển khai grasp/lift thì chỉ claim đến physical approach, không claim manipulation.

## Việc có thể làm ngay ở lượt robot kế tiếp

1. Không đổi ngưỡng IK giữa các lượt trong cùng một nhóm kết quả; `IK40MM-START-002` đã là cấu hình exploratory riêng.
2. Chạy 2 lượt pilot chỉ để thử logger, một clear và một degraded/partial-occlusion, robot đứng yên nếu chưa có safety-approved candidate planner. Lưu RGB-D/status/TF/joints, source/receive times, pose/ref nếu có; không gọi là B0–B4.
3. Hoàn tất đo CAL holdout và palm/tool-frame check trước khi dùng centimetre-level errors hoặc authorization threshold.
4. Sau khi B0–B4 adapters/scorers được implement và simulation/replay kiểm tra, chạy pilot paired nhỏ; khóa config/thresholds, rồi tách calibration data khỏi final held-out evaluation.

## Bảng hiện trạng theo claim

| Claim/đầu ra | Đã có | Còn thiếu để báo cáo đúng |
|---|---|---|
| B0–B4 per-trial | Chỉ aggregate operator-reported 111/117, 95/102, 89/97, 80/86, 85/94; một IK pre-grasp pilot riêng | Log từng trial, method/condition mapping, timing, reject/failure, per-hand errors, body adjustment, intervention; xác minh aggregate từ archive nếu còn |
| Pose uncertainty calibration | Health signals và FoundationPose stream | Independent synchronized reference, valid extrinsic, disjoint calibration/held-out placements, predicted bounds và coverage analysis |
| Active sensing | Spec/pilot schedule | B3/B4 scorers and physical view actions, matched geometry-only ablation, predicted-vs-realized logs |
| Runtime | FP worker/source-to-bag timing lịch sử | Full decision cycle, exact command timestamp, pose age at command, block profiling/sample counts |
| Task-level | Một pre-grasp live IK run; 12/8 mm measured clearances | Per-hand 3D error, stable simultaneous hold under locked threshold, trial sequence; grasp/lift pipeline and independent success check if claimed |

## Nguồn protocol/code

- `../experiment_contract_g1_2026-09-25/METHOD_SPEC.md`
- `../experiment_contract_g1_2026-09-25/OUTCOME_LOCK.yaml`
- `../experiment_contract_g1_2026-09-25/CURRENT_GAPS.md`
- `../experiment_contract_g1_2026-09-25/trial_summary_template.csv`
- `../runtime/README.md`
- `IK_GATE40MM_STARTPOSE_TRIAL_002_2026-10-23.md`
