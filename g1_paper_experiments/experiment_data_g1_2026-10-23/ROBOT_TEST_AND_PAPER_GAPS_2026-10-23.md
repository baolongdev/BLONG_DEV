# Kiểm tra robot và dữ liệu còn thiếu cho bản SAS — 23/10/2026

## Phạm vi và kết luận

Đã đối chiếu toàn bộ [SAS_Revised_Annotated.pdf](../../SAS_Revised_Annotated.pdf) với [REVISION_GUIDE_VI.md](../../REVISION_GUIDE_VI.md), kiểm tra workspace G1 đang chạy, thu feedback **chỉ đọc** trên robot và kiểm toán một log timing cũ. Sau khi camera được nối lại, đã ghi thêm [pilot RGB-D/FoundationPose tĩnh](camera_reconnected_001/TRIAL.md). **Không gửi lệnh tay, thân hoặc di chuyển robot.** Không có trial B0–B4 mới trong lần kiểm tra này.

Tại preflight đầu ngày có hai giới hạn; trạng thái camera đã thay đổi sau đó:

1. Ban đầu `/camera/aligned/status` báo `camera absent`; **camera đã được nối lại** và trial tĩnh 31,092 s sau đó có RGB-D, FoundationPose pose và reference pose. Xem [TRIAL.md](camera_reconnected_001/TRIAL.md). Không dùng trạng thái camera ban đầu để mô tả thời điểm ghi trial mới.
2. Ban đầu localization đợi SLAM. Sau yêu cầu sửa, đã gọi `/g1/robot/start_mapping`; mapping odometry phát khoảng 10 Hz và `localization_adapter` cùng `velocity_guard` chuyển sang healthy. Sau đó chạy một goal `large_box_v1` qua action **dry-run**: node đề xuất `yaw_right`, thực thi 0 primitive, không có Twist publisher. Nav2 vẫn chưa được cấu hình/activate. Xem [SLAM recovery](SLAM_RECOVERY_2026-10-23.md) và [dry-run result](ALIGNMENT_DRY_RUN_2026-10-23.md); không có lệnh di chuyển nào được gửi.

Bảng 524 trial trong PDF là **số đếm tổng hợp do nhóm cung cấp**, không phải 524 bản ghi từng trial có thể kiểm chứng trên máy này. Các số đó không được thay bằng kết quả của preflight hôm nay. Kết quả visual pre-grasp cũng không chứng minh sai số palm 30 mm/10° duy trì 1 s, grasp/lift, hoặc lợi ích acquisition.

## Số liệu mới đo được trên G1 hôm nay

**Bổ sung lần đọc live sau khi FoundationPose đã hoạt động:** xem
[LIVE_RUNTIME_CHECK_2026-10-23.md](LIVE_RUNTIME_CHECK_2026-10-23.md). Trong 15 s,
34 source frame duy nhất đều tracking/pose hợp lệ; `cycle_compute_ms` median/p95
456,084/569,509 ms. Đây là worker status timing, không phải decision-cycle
latency. Cùng lần kiểm tra, safety/TF healthy nhưng Nav2 action, lifecycle,
costmap và robot control-state service không khả dụng; không phát lệnh chuyển động.

**Cập nhật mới hơn sau khi nạp đúng ROS environment:** code `g1_nav_doctor.py`
đã có đường `--activate-navigation` tường minh và preflight-guarded; Nav2 được
activate, diagnostic trả `ready=true`, sau đó alignment action chạy ở dry-run
và chỉ đề xuất `yaw_right` (0 primitive). Xem
[PIPELINE_BRINGUP_2026-10-23.md](PIPELINE_BRINGUP_2026-10-23.md). Không gửi goal
Nav2 hay lệnh chuyển động. Các blocker IK/tay và transform vẫn còn.

**IK preflight pose live hiện tại:** phép giải offline trên pose FoundationPose
live bị reject cả hai tay (trái 172,46 mm / 25,16°; phải 106,99 mm / 22,08°),
không gửi kết quả xuống arm SDK. Đây là residual của model, không phải sai số
palm vật lý. Chi tiết tại
[CURRENT_LIVE_IK_PREFLIGHT_2026-10-23.md](CURRENT_LIVE_IK_PREFLIGHT_2026-10-23.md).

| Phép kiểm tra | Số đo và cách hiểu | Dữ liệu gốc |
|---|---|---|
| Tần số feedback 12 s | `/lowstate` reliable 5.780 thông điệp (~481,7 Hz); `/lf/lowstate` 244 (~20,3 Hz); `/dog_odom` 610 (~50,8 Hz). Đây là tốc độ nhận, không phải tốc độ điều khiển/độ chính xác tay. | [feedback_rate_001.json](read_only_preflight/feedback_rate_001.json) |
| Feedback tĩnh 10,003 s | 106 mẫu LowState IMU, 3.710 dòng motor (35 chỉ số), 170 mẫu odom, 19 status FoundationPose, **0 pose FoundationPose**, 0 dòng feedback Dex3. Có 121 mẫu `/cmd_vel_safe`, tất cả đều bằng 0. | [capture_summary.json](read_only_preflight/static_feedback_001/capture_summary.json), các CSV cùng thư mục |
| 29 khớp được đặt tên | 106 mẫu/khớp cho 29 khớp URDF; 6 chỉ số motor 29–34 được giữ riêng, không gán thành khớp có tên. Tick LowState và thời điểm host nhận đều được lưu. | [joint_states_named.csv](read_only_preflight/static_feedback_001/joint_states_named.csv), [summary](read_only_preflight/static_feedback_001/joint_states_named.summary.json) |
| Trạng thái tĩnh | Dịch chuyển odom đầu–cuối theo mặt phẳng 0,406 mm (không phải phép đo chính xác tuyệt đối); IMU roll 0,04027–0,04082 rad, pitch 0,02533–0,02624 rad, yaw −0,00972 đến −0,00839 rad. | [dog_odom.csv](read_only_preflight/static_feedback_001/dog_odom.csv), [lowstate_imu.csv](read_only_preflight/static_feedback_001/lowstate_imu.csv) |
| Safety trong capture | `robot_interface stop_latched` 40 mẫu; `localization_adapter waiting for SLAM localization` 37; `velocity_guard` bị chặn vì localization 37; `body_tf healthy` 36; `cloud_filter healthy` 28. FoundationPose ở `warm_idle`, không tạo pose. | [safety_status.csv](read_only_preflight/static_feedback_001/safety_status.csv), [foundationpose_status.csv](read_only_preflight/static_feedback_001/foundationpose_status.csv) |

Các tần số và dải trên chỉ mô tả cửa sổ ngắn tại thời điểm thu; không phải số liệu của 524 trial. Đây cũng chưa phải feedback đồng bộ với FoundationPose vì không có pose. Không suy ra sensor-to-command latency từ host receive timestamps.

## Kiểm toán timing đã lưu từ 21/10

Nguồn: [foundationpose_runtime_samples.csv](../experiment_data_g1_2026-10-21/live_runtime_check_2026-10-21/foundationpose_runtime_samples.csv). File có 31 dòng status nhưng chỉ 30 `rgb_source_frame_id` duy nhất. Dòng chỉ số 15 (đếm từ 0) dùng frame ID `1792582602966081000` với status timestamp sớm hơn source time **10.794,531 ms**, và sao chép cùng timing/ID với dòng 16. Loại dòng 15, giữ dòng 16, còn 30 frame duy nhất. Tính median và p95 theo nearest-rank trên 30 dòng:

| Trường status | Median | p95 |
|---|---:|---:|
| `cycle_compute_ms` | 430,947 ms | 590,509 ms |
| `yolo_inference_ms` | 74,115 ms | 122,828 ms |
| `track_inference_ms` | 298,811 ms | 449,418 ms |
| `pipeline_fps` | 2,282 Hz | 2,410 Hz |

Đây là **worker/status timing** của một recording lịch sử nhỏ, không phải full decision cycle, validation runtime, pose age tại lệnh, hoặc timing của 524 trial. Không điền các ô E05 tương ứng bằng các giá trị này.

## Đối chiếu các dấu còn thiếu trong PDF

| Dấu | Có thể điền từ máy hiện tại? | Dữ liệu còn cần / nhận xét |
|---|---|---|
| M00 | Một phần | Workspace hiện tại ở commit `876d73cb424b8cc2d1cb891df3bd72de142f4830`; **chưa chứng minh** là revision dùng cho 524 trial. Cần code/config và mapping B0–B4 đúng thời điểm chạy. |
| M01 | Một phần | Snapshot có mask IoU và depth **coverage** của CAD projection, không có rendered-depth residual; temporal speed tính trên camera-frame pose, chưa có ego-motion compensation. Cần xác định revision thực chạy, normalization/window/missing-feature handling. |
| M02 | Không | Chưa thấy mô hình uncertainty conditional mixture, checkpoint/manifest, split train–calibration–test hoặc held-out reference trong snapshot. Cần đúng mô hình thực dùng trước khi thử coverage. |
| M03 | Một phần | Có URDF G1 29 DOF và palm-like fixed links, nhưng chưa xác thực frame tiếp xúc bàn tay thực, IK solver, synchronized trajectory, limits và collision checker của trial. Node grasp alignment hiện tại ghi rõ không thực hiện arm/hand motion. |
| M04 | Không | Thiếu action primitives/predictor và các cặp before–after action. Camera và motion guard hiện không cho tạo cặp mới. |
| M05 | Không | Chưa tìm thấy B3 objective, B4 cost weights/L/threshold cùng executable configs. Không thể suy ra từ aggregate completion. |
| M06 | Không | Chưa xác minh M/K/alpha/delta, tách mẫu, settling/confirmation hay validation runtime. Timing worker nêu trên không thay thế. |
| E01 | Một phần | Xác nhận feedback của 29 khớp hiện tại; D435i đã nối lại và CameraInfo được lưu trong [pilot mới](camera_reconnected_001/TRIAL.md). Camera-to-body trong config là giá trị provisional, **không gán là extrinsic đã deploy** của 524 trial. Cần ngày/session, bản tay/robot/controller, máy tính và transform đã deploy. |
| E02 | Không | Chỉ có tổng theo B0–B4 trong PDF; thiếu condition/session, reset/order/exclusion, protocol version và trial sheet. |
| E03 | Một phần | PDF định nghĩa completion bằng quan sát hai tay tới pre-grasp. Cần video/observer/intervention và trial IDs; chưa có per-palm error hoặc hold duration đo định lượng. |
| E04 | Không | Table IV time/views/travel/cost B3–B4 vẫn trống; cần action-event log của **mọi trial**, kể cả thất bại/từ chối. Không dùng budget 10 s/0,30 m làm outcome. |
| E05 | Một phần | Đã audit worker/status timing cũ 30 frame; [pilot mới](camera_reconnected_001/TRIAL.md) đo thêm camera callback, FP worker và source-to-bag-record. Vẫn thiếu pose age tại command, full decision cycle, validation runtime và số liệu từng physical trial. |
| E06 | Không | Thiếu reference pose độc lập hoặc nhãn rõ `same-camera`, held-out split, predicted regions/coverage và đối chiếu feasibility với outcome thật. |

**Xung đột implementation:** config hiện tại `g1_grasp_alignment`/`g1_box_alignment` ở `dry_run=true`, `enable_motion_output=false`; code hiện có không cho thấy executable policy B0–B4, arm IK/path planner, task-aware predictor hoặc mixture uncertainty. Điều này không phủ nhận trial lịch sử trên máy khác, nhưng **không thể dùng snapshot này để chứng thực Method hoặc tái chạy B0–B4**. `REVISION_GUIDE_VI.md` nhắc `main.tex`, `data/physical_counts_corrected.csv`, `data/computed_summary.json`, `analyze_and_plot.py`, `figures/r001_recovery.pdf`; các file đó không hiện diện trong workspace được quét, nên chưa thể tái lập package biên tập từ đây.

## Việc cần làm tiếp để có số dùng cho bản thảo

1. **Đã khôi phục camera và ghi pilot read-only:** D435i có RGB/depth/CameraInfo, FoundationPose pose/status. Kết quả và raw bag ở [camera_reconnected_001](camera_reconnected_001/TRIAL.md). Không gắn nhãn ground truth độc lập vì AprilTag cùng camera.
2. **Truy xuất archive của 524 trial trên máy khác:** trial-level CSV/log/video, phiên code/config, phân bố điều kiện, action events, timestamps và endpoint evidence. Đây là đường ngắn nhất để điền E01–E06 mà không lặp lại hàng trăm trial. Chỉ có tổng 5 hàng hiện không đủ cho Table IV, coverage hay latency.
3. **Trước bất kỳ thử chuyển động nào:** bật Nav2 theo cấu hình và xác nhận action server/costmaps; khôi phục B0–B4 executor cùng arm IK/trajectory, vì bản deploy hiện tại chưa có các policy đó. SLAM guard đã healthy; không bypass safety để lấy số.
4. Nếu không thể khôi phục executable implementation hay trial logs, **giữ các dấu M/E chưa chứng minh hoặc sửa claim cho đúng phạm vi số liệu hiện có**; không tạo thời gian, sai số tay, coverage hay acquisition cost “lý tưởng”.

## Nguồn và khả năng tái kiểm

- Hai tài liệu yêu cầu: [PDF](../../SAS_Revised_Annotated.pdf), [hướng dẫn](../../REVISION_GUIDE_VI.md).
- Script đo read-only: [feedback_rate_probe.py](../tools/feedback_rate_probe.py), [annotate_joint_feedback.py](../tools/annotate_joint_feedback.py). Capture tĩnh giữ CSV nguyên gốc và summary trong [static_feedback_001](read_only_preflight/static_feedback_001/).
- URDF dùng để gán tên khớp: [g1_29dof.urdf](../robot_handoff/handoff_g1_alignment_2026-09-14/A_robot_model/g1_29dof/g1_29dof.urdf), SHA-256 `aaa1e33640109dadaaae8bd89707f31f3d2f4efed6f148283e30ff7e1ee22131`.
- Kiểm toán timing: đếm ID, loại dòng timestamp bất khả thi, sau đó lấy median và nearest-rank p95; không sửa CSV gốc.

## Cập nhật capture live RGB-D/FoundationPose (11:30, cùng ngày)

Sau phần trên, đã ghi capture RGB-D/FoundationPose 34,485 s khi worker đang
tracking; không gửi Nav2 goal hay lệnh thân/tay. Có 92 source frame pose duy
nhất, 92/92 `pose_valid`, tracking 100%, và 92/92 record có RGB/depth source
frame ID trùng nhau. `cycle_compute_ms` median/p95 363,348/450,604 ms; source
to bag record delay median/p95 53,436/101,068 ms. Đây là timing worker/recorder,
không phải policy decision hoặc command latency.

Trong cùng bag, độ lệch lặp lại camera-frame translation có population std X/Y/Z
= 7,01/1,17/1,95 mm; orientation dispersion tới SO(3) medoid median/p95
= 1,286/2,631°. Vì không có reference độc lập, các số này chỉ mô tả repeatability
trong capture ngắn, không chứng minh pose accuracy hoặc calibrated uncertainty.
Chi tiết, CSV, JSON, bag và script tái lập ở
[RGBD_SYNC_AND_TRACKING_2026-10-23.md](RGBD_SYNC_AND_TRACKING_2026-10-23.md).

**Làm rõ chẩn đoán RGB transport:** phép đo callback arrival skew trước đó cho
raw p50/p95 71,405/80,026 ms và compressed −3,042/−0,821 ms, nhưng header stamps
khớp. Capture live sau đó chứng minh worker (vẫn `--rgb-transport raw`) phát
pose với RGB/depth source frame IDs bằng nhau 92/92 lần. Do đó không kết luận raw
đang làm hỏng pairing/tracking; compressed chỉ là cấu hình được ưu tiên thử,
chưa được nạp vào tiến trình systemd hiện tại. Việc restart service cần quyền
systemd của người vận hành.

Capture mới **không phải kết quả B0–B4**: chưa có reference pose độc lập, stance
comparison, arm approach, hai tay, grasp/lift, hoặc task-level trials. Các
aggregate operator nhớ trước đây vẫn không thay cho trial-level evidence.

Sau capture, alignment dry-run được chạy lại với pose live: đề xuất primitive
`right` tại `(x=0,556 m, y=−0,089 m, yaw=−0,005 rad)`, thực thi 0 primitive.
Đây chỉ là smoke test perception→decision; transform/stance bounds còn
provisional, không dùng làm lệnh chuyển động hoặc thành công vật lý. Xem
[chi tiết alignment dry-run](ALIGNMENT_DRY_RUN_2026-10-23.md).

## Sửa cấu hình kích thước IK và chạy lại gate live

Đối chiếu kích thước vật thật 355×235×145 mm với quy ước frame trong
`boxTargetSize.js`/`armIk.js` phát hiện shared state đã bị nhập ngược trục
`[0.36, 0.24, 0.15]`. Cập nhật qua state API revision 7→8 thành
`[0.235, 0.355, 0.145]` m trong hệ IK (Y là bề rộng tách hai tay), đồng thời
sửa help text EN/VI và build lại UI.

Với pose live mới (`pose_seq=580`, tracker valid, IMU age <1 ms), IK dry-run
vẫn reject cả hai tay: vị trí thùng `(0.656, −0.087, 0.784) m`; sai số vị trí
trái/phải `307.6/197.6 mm` (giới hạn 25 mm), sai số hướng `27.14°/20.87°`.
Không phát joint target. Kết quả cho thấy sửa kích thước là cần nhưng không
đủ: pose hiện tại còn ngoài tầm theo mô hình. Xem
[báo cáo dimension fix và IK retest](IK_DIMENSION_FIX_AND_LIVE_RETEST_2026-10-23.md).

Sau khi người vận hành đưa thùng lại gần hơn, đã chạy thêm 5 mẫu FoundationPose
liên tiếp và cùng IK dry-run. Tracker vẫn `tracking`, nhưng confidence chỉ
0.368–0.586 và có một frame miss. Sai số IK vị trí trái/phải lần lượt khoảng
39.5–40.4 mm và 13.1–13.2 mm; sai số hướng khoảng 140.6–141.0° và
130.4–130.8°. Vì vậy vẫn **không authorize/không chuyển động**: tay phải qua
gate vị trí nhưng cả hai tay fail orientation gate 36°. Pose đã quy đổi có
roll/yaw gần 180°, cần xác minh object axes/frame mapping với ảnh live trước
khi sửa thêm code. Đây là dry-run kỹ thuật, không phải kết quả B0–B4 hay
approach vật lý. Chi tiết từng mẫu ở
[IK retest report](IK_DIMENSION_FIX_AND_LIVE_RETEST_2026-10-23.md).

Đối chiếu frontend/backend tiếp tục phát hiện backend dùng hiệu chỉnh trục Z
`+90°` trong khi frontend dùng `−90°`; đã sửa backend và thêm regression test
(3/3 test pass). Retest 5 pose live sau khi người vận hành xác nhận thùng
thẳng: detector có mặt ở cả 5 mẫu, confidence 0.422–0.898. Yaw quy đổi trở về
gần 0 nhưng roll vẫn gần 180°. IK vẫn reject: residual vị trí trái 27.7–31.3
mm, phải 14.2–14.9 mm; residual hướng trái 139.4–139.9°, phải 131.9–132.6°.
Không phát lệnh chuyển động. Còn cần xác minh trục mesh/object pose; không dùng
kết quả này làm B0–B4. Chi tiết ở
[báo cáo IK retest](IK_DIMENSION_FIX_AND_LIVE_RETEST_2026-10-23.md).

Kiểm tra offline thêm các nhánh đối xứng cuboid: pose thô cho
`dot(world_up, box_Z)=−0.9985`, trái với xác nhận thùng đang dựng thẳng. Đã
thêm upright-cuboid resolver có regression test: khi trục cao 145 mm được báo
hướng xuống, chọn nhánh tương đương quay 180° quanh local Y, giữ nguyên pháp
tuyến mặt tag local Y. Backend test suite hiện **4/4 pass**. Live solve ở vị
trí hiện tại vẫn reject tay trái (32.3 mm, 40.5°); tay phải pass (13.6 mm,
26.9°), nên không gửi joint target.

IK workspace sweep (chỉ mô phỏng, giữ Y/Z/orientation và clearance 90 mm) dự
đoán ở x=0.35 m cả hai tay qua gate (trái 14.1 mm/31.3°, phải 9.4 mm/20.8°),
trong khi x≈0.40 m hiện tại tay trái fail. Camera extrinsic, va chạm và đường
đi cánh tay chưa kiểm chứng; đây không phải chỉ dẫn chuyển vị trí an toàn hay
kết quả B0–B4. Xem [báo cáo IK](IK_DIMENSION_FIX_AND_LIVE_RETEST_2026-10-23.md).

Sau khi người vận hành đặt thùng sát hơn, pose live khoảng
`(0.338, −0.008, 0.809) m`; 5/5 mẫu IK với nhánh upright đều pass:
trái `12.96–13.20 mm / 29.11–29.50°`, phải `9.78–9.91 mm / 19.08–19.48°`.
`solve()` trả `ok=true` và 12 joint targets, nhưng không gửi xuống robot.
FoundationPose health pass (pose age 0, fail count 0, visibility 0.842, depth
coverage 0.977, CAD IoU 0.803), nhưng detector miss count đã lên 260, confidence
0. Cần xác minh ảnh hiện tại và an toàn đường đi trước bất kỳ chuyển động nào.
Đây vẫn là IK readiness, không phải thử nghiệm tiếp cận vật lý/B0–B4. Xem
[preflight hiện tại](CURRENT_LIVE_IK_PREFLIGHT_2026-10-23.md).

Ảnh RGB live đồng bộ gần thời điểm pose (frame ID
`1792736759733837271`) đã lưu tại
`live_ik_preflight_after_reposition/rgb_camera_frame.jpg`. Quan sát ảnh: thùng
chiếm phần dưới ảnh, cạnh gần/tag bị cắt ở mép dưới; detector miss count 575
(sau đó 607), confidence 0. FoundationPose vẫn có CAD IoU 0.803 và depth
coverage 0.974 nhưng đây là track liên tục không có detection mới. Giữ nguyên
IK pass như kết quả có điều kiện; chưa có physical approach result.
