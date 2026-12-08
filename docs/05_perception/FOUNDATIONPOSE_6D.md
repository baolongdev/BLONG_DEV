# FoundationPose 6D, registration và tracking

> Cập nhật 2026-12-08 · PER-03 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · VERIFIED E02 trong cảnh tĩnh · EXPERIMENTAL triển khai robot

**English technical abstract.** A Jetson worker uses aligned RGB-D, intrinsics, a segmentation mask and a CAD mesh to register and track camera-relative 6D object pose.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

FoundationPose xác định pose 6D của thùng tương đối camera. Bản triển khai là model-based với mesh hộp, dùng detector và tình trạng hình học để quản lý tracking.

## 2. Cơ sở lý thuyết

Pose là ma trận đồng nhất T có hàng khối trên [R t] và hàng cuối [0 0 0 1] ánh xạ điểm từ hệ mesh tới optical frame. Registration khởi tạo estimate từ ảnh/depth/mask và CAD. Tracking refine theo prior. Hộp đối xứng hoặc ít texture có thể dẫn tới nghiệm xoay tương đương.

## 3. Kiến trúc và luồng dữ liệu

Publisher RGB-D → `DdsRgbdSource` ghép mẫu và lấy K → mask ROI → FoundationPose register/track → health state → supervisor publish DDS pose/status → dashboard/IK và alignment.

## 4. Hiện thực trong mã nguồn

`load_foundationpose` tạo estimator từ mesh, scorer/refiner upstream. `run_tracking_session` điều phối capture, đăng ký và cập nhật. `TrackingStateMachine` dùng geometry, dự báo visibility, coverage depth, tốc độ biến đổi và detector để hạ trạng thái hoặc reacquire. `FoundationPoseSupervisor` quản lý tiến trình và xuất telemetry.

State logic có `tracking`, `degraded`, `lost`, `out_of_view`, `reacquiring` và `registering`. Cấu hình `degraded_pose_valid` quyết định degraded còn dùng được theo policy hay phải chờ mẫu mới. Mặc định CLI chưa bật. Worker ghi ma trận 4×4 và diagnostic qua tệp tạm rồi replace. Khi đọc log worker, `position_m` và `quaternion_xyzw` nằm trong `camera_color_optical_frame`. Đối chiếu RGB/depth source frame IDs và `sync_delta_s` trước khi ghép dữ liệu với calibration.

## 5. Giao diện và hợp đồng dữ liệu

| DDS wire | Dữ liệu/contract |
| --- | --- |
| `rt/camera/aligned/camera_info` | Intrinsics K |
| `rt/foundationpose/pose` | ROS-compatible String chứa JSON. `camera_T_object` trong trường `matrix` với translation theo m, kèm validity và diagnostic |
| `rt/foundationpose/status` | State, pose_valid, health và timing |
| `rt/foundationpose/control` | Điều khiển vòng đời tracker. Phải qua nguồn/operator được phép |

## 6. Cấu hình

| Parameter | CLI default | Supervisor | Đơn vị/ảnh hưởng |
| --- | --- | --- | --- |
| mesh | Placeholder CLI | `scripts/box.obj`, scale 1,0 | Đỉnh mesh theo m |
| tracking policy | yolo-gated | resilient | Chiến lược health/reacquire |
| pipeline-rate-hz | 3 | 10 | Hz mục tiêu, khác throughput |
| register/track iters | 3/4 | 2/2 mặc định wrapper | Override track theo môi trường |
| sync tolerance | 0,15 | Theo default trừ override | giây, cửa sổ ghép |
| min/max depth | 0,15/2,0 | Theo default trừ override | m, biên hình học |

## 7. Cài đặt và thực thi

Supervisor định hướng chạy trong venv FoundationPose trên Jetson. E01 quan sát worker thật với `finetuned-yolo`, RGB compressed, `resilient`, rate mục tiêu 10 Hz và basename mesh `box.obj`. Revision và checksum của weight/mesh, package venv và hiệu năng live vẫn CONFIGURATION NOT VERIFIED. Xem manifest trước khi tái triển khai.

## 8. Luồng vận hành

Chờ stream và intrinsics → chọn mask → register → track frame mới → đo health → giữ valid hoặc báo degrade/mất track và tìm lại. Consumer phải xét timestamp, trạng thái valid và transform trước khi dùng nghiệm.

## 9. Kiểm thử và kiểm chứng

E02 ghi 92 pose hợp lệ trên 92 frame nguồn, 34,485 s. `cycle_compute_ms` median/p95 363,348/450,604 ms. Độ phân tán X/Y/Z 7,01/1,17/1,95 mm và góc median 1,286°. Ground truth capture vắng mặt.

## 10. Xử lý sự cố

| Triệu chứng | Phân lớp kiểm tra | Hướng xử lý |
| --- | --- | --- |
| Có detection nhưng invalid | Dải depth, K, silhouette, độ mới | Giữ đầu ra chưa đủ điều kiện cho IK |
| Pose nhảy yaw | Độ đối xứng, che, metric rotation | Đối chiếu mẫu gốc và holdout |
| Worker chậm | Tách compute/callback/encode | Đánh giá cả mode overlay và GPU |

## 11. Hạn chế và phát triển

Độ chính xác tuyệt đối cần reference độc lập, calibration validated, đa góc/điều kiện và các phiên độc lập. Chưa có latency end-to-end đến lệnh.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Pose 6D của thùng được ước lượng từ RGB-D và mô hình CAD, với segmentation hỗ trợ khởi tạo và tái đánh giá. Capture tĩnh ghi 92 pose hợp lệ, cung cấp độ phân tán và thời gian compute của worker trong cảnh quan sát. Chưa xác minh được accuracy tuyệt đối hoặc chất lượng khi mang tải.

## Walkthrough V2 từ DDS đến estimator và consumer

### Hợp đồng pose và lựa chọn backend

Với pixel đã căn $(u,v)$ và depth $z$ theo mét, $p_C=zK^{-1}[u,v,1]^T$. Một pose xuất ra thỏa $p_C=R_{CO}p_O+t_{CO}$. Vector $p_O$ theo hệ của mesh, nên dịch origin hoặc scale mesh làm thay đổi ý nghĩa pose ngay cả khi overlay còn trùng hình. Căn depth vào màu chỉ xác định quan hệ giữa hai camera trong cụm D435i. Phép camera–body dùng cho chuyển động là phép khác và cần provenance CAL riêng.

| Giai đoạn | Cấu trúc, timestamp và quyền sở hữu | Điểm nguồn |
| --- | --- | --- |
| `DdsRgbdSource._on_rgb` và `_on_depth` | Callback tạo tuple ID, stamp, ảnh. Với ROS schema ID lấy từ stamp nano giây. RGB dùng ảnh H×W×3, depth 16-bit theo mm được đưa về float mét. Kiểm stride và endian trước giải mã | [Callback RGB-D](../../unitreeg1_ws/scripts/foundationpose_dds.py#L380) |
| `DdsRgbdSource.read` | Với ROS schema lấy giao hai buffer theo ID chính xác, đọc cặp mới và bỏ mục cũ. Legacy dùng chênh timestamp và `sync_tolerance`. Timeout trả lỗi thiếu cặp. CameraInfo có kiểm dimensions | [Chọn cặp](../../unitreeg1_ws/scripts/foundationpose_dds.py#L513) |
| `load_foundationpose` | Load mesh, normal và tạo scorer/refiner upstream. Oriented bounds dùng cho overlay. Chất lượng geometry phụ thuộc đơn vị và origin mesh | [Estimator](../../unitreeg1_ws/scripts/foundationpose_dds.py#L1115) |
| `run_resilient_pose_worker` | Đăng ký với mask, sau đó track dựa trên pose trước. Depth, visibility, tốc độ biến đổi và detector watchdog cập nhật health. Reacquire phụ thuộc mẫu mới và chính sách | [Resilient worker](../../unitreeg1_ws/scripts/foundationpose_dds.py#L1226) |
| `save_and_report` và `save_pipeline_status` | Worker ghi ma trận vào file và JSON diagnostics bằng replace từng file. JSON log stdout chứa `position_m`, `quaternion_xyzw` và ID cặp. Hai file được replace riêng, cần giữ provenance của phiên đọc | [IPC worker](../../unitreeg1_ws/scripts/foundationpose_dds.py#L1167) |
| `FoundationPoseSupervisor._publish_pose_if_changed` | Đọc signature mtime/size, bỏ dữ liệu trước mốc reset rồi phát ROS-compatible String JSON chứa `timestamp`, `frame_id`, `transform`, `valid`, `matrix`, `diagnostic`. Consumer phải đọc `matrix` và `valid` ở biên DDS | [Publisher](../../unitreeg1_ws/scripts/foundationpose_service.py#L426) |

**Điểm khác nhau giữa stdout và DDS.** Orientation quaternion được in trong log worker. Payload DDS dùng ma trận và nhúng diagnostic. `valid` ở lớp payload được lấy từ `pose_valid` của diagnostic. `timestamp` payload là timestamp diagnostic, nên muốn đo source-to-command cần lưu stamp nguồn và UID cặp tại consumer thay vì dùng riêng timestamp payload.

### Background, cấu hình và trade-off

Registration từ mask hiện tại có thể thoát khỏi prior sai nhưng đắt hơn và phụ thuộc mask đủ sạch. Tracking tận dụng prior nhưng lỗi có thể duy trì nhiều frame. `TrackingStateMachine.observe` nhảy LOST ngay khi geometry lỗi nghiêm trọng. Visibility thấp tích lũy để chuyển OUT_OF_VIEW. Với lỗi detector riêng, code giữ DEGRADED giữa các lần watchdog để một phép đo false không bị tính nhiều lần theo nhịp tracker. Mẫu hồi phục phải đủ trước khi trở lại TRACKING. Đây là mô tả hiện thực theo [state machine](../../unitreeg1_ws/scripts/foundationpose_tracking.py#L93), còn chọn threshold tối ưu là vấn đề thí nghiệm.

| Parameter | Project CLI | Supervisor checkout | Quan sát argv E01 | Ảnh hưởng |
| --- | --- | --- | --- | --- |
| RGB transport | compressed | compressed trừ override | compressed | Decode/JPEG và băng thông. ROS schema vẫn ghép stamp chính xác |
| detector backend | YOLOE | Fine-tuned nếu local export hiện diện, nếu thiếu chọn YOLOE | finetuned-yolo | Khác weight, preprocessing và semantics của score |
| pipeline rate | 3 Hz mục tiêu | 10 Hz mục tiêu | 10 Hz yêu cầu | Khả năng bão hòa worker cần đo theo source frames |
| tracking policy | yolo-gated | resilient | resilient | Khác quan hệ tracker/detector watchdog |
| tracking iters | 4 | 2 mặc định wrapper | NOT VERIFIED | Compute và chất lượng refine trong cảnh khó |

Chi tiết thuật toán scoring/refinement thuộc bản FoundationPose upstream. Repo nhóm kiểm được cách tạo scorer/refiner và gọi register/track. Phiên bản model weights, tensor nội bộ và ABI của venv trên host chưa được kiểm nên không suy từ paper ra nội dung checkpoint. [Paper FoundationPose](https://arxiv.org/abs/2312.08344).

### Chẩn đoán, kiểm thử và mở rộng

Nếu raw visual còn hình nhưng pose hết valid, khoanh theo thứ tự cặp timestamp, K đúng profile, mask/area, coverage depth, consistency của geometry và trạng thái reacquire. Khi người vận hành reset, đối chiếu mốc `_pose_not_before` để loại mẫu tồn. Khi thay transport hoặc weight, chạy lại fixture cặp stamp, record backend branch và hash, đo compute/queue theo unique frame. Khi sửa payload, kiểm cả dashboard, alignment C++ và chuyển đổi IK trước khi nghiệm thu.

E02 ước tính từ 92 frame tĩnh. Forward FPS được yêu cầu và FPS do capture ghi khác nhau. IoU 0,739 là median overlap detector/CAD ở cảnh đó. Tuyệt đối hóa pose đòi hỏi reference độc lập ở nhiều vị trí/góc, có quy ước đối xứng. [Thiết kế phép đo](../16_testing_validation/EVALUATION_PROTOCOLS.md) · [Bảng thử nghiệm](../16_testing_validation/EXPERIMENT_REGISTER.md).

## 13. Tham chiếu và truy xuất

- [`unitreeg1_ws/scripts/foundationpose_dds.py`](../../unitreeg1_ws/scripts/foundationpose_dds.py)
- [`unitreeg1_ws/scripts/foundationpose_tracking.py`](../../unitreeg1_ws/scripts/foundationpose_tracking.py)
- [`unitreeg1_ws/scripts/foundationpose_service.py`](../../unitreeg1_ws/scripts/foundationpose_service.py)
- [`unitreeg1_ws/systemd/foundationpose.service`](../../unitreeg1_ws/systemd/foundationpose.service)
- [`unitreeg1_ws/scripts/box.obj`](../../unitreeg1_ws/scripts/box.obj)
- [`unitreeg1_ws/docs/FOUNDATIONPOSE_DDS_SERVICE.md`](../../unitreeg1_ws/docs/FOUNDATIONPOSE_DDS_SERVICE.md)
- [Nguồn công khai](https://arxiv.org/abs/2312.08344)

## Model-based pose, đối xứng và thiết kế benchmark

Detection 2D khoanh vùng pixel. Kết hợp depth và intrinsics có thể suy một điểm hoặc centroid 3D, nhưng một điểm không đủ xác định ba bậc tự do xoay. Với CAD đã định nghĩa hệ O, registration cần tìm $T_{CO}$ giải thích đồng thời bề mặt nhìn thấy, depth và hình chiếu. Paper FoundationPose mô tả model-based và model-free, cách tạo/render hypothesis, refine và chấm điểm. Ở checkout này `load_foundationpose` cấp mesh, normals, scorer/refiner và context cho API upstream, còn worker gọi `estimator.register` với `rgb`, `depth_clean`, `K` và `ob_mask`. Bước chuyển từ register sang tracking dùng pose mới như prior. Số hypothesis, kiến trúc layer và cấu hình GPU đang chạy phụ thuộc bản upstream đã cài. Không có căn cứ xác nhận mode model-free của robot. [Paper](https://arxiv.org/abs/2312.08344) · [Call site registration](../../unitreeg1_ws/scripts/foundationpose_dds.py#L1951).

Nếu hộp có các mặt đối xứng, hai rotation có thể cho cùng silhouette hoặc depth. Báo chênh góc geodesic trên $SO(3)$ khi mục tiêu là nhất quán frame. Khi ground truth định nghĩa tương đương đối xứng $G$, phép đo có thể lấy min sai số qua $G$. ADD tính khoảng cách trung bình của cùng điểm mesh qua hai pose estimate/reference. ADD-S dùng điểm gần nhất của mesh model đã transform để giảm phạt cho vật đối xứng. Cả hai dùng m và cần thông báo S là điểm/thước mẫu CAD, cách căn origin, mức tách scene và phép đo ground truth. Đối xứng được chấp nhận cho nhận biết hình học có thể vẫn đổi mặt grasp, nên công bố cả tiêu chí đối xứng và dấu mặt approach.

### Cửa sổ báo cáo tĩnh

RX-04 ghi 34,485 s trong một cảnh tĩnh, không có robot move command trong quy trình được mô tả ở báo cáo capture. Summary CSV/JSON được lọc theo frame ID nguồn nên 92 là số pose sources ghi được, không đại diện tất cả 373 RGB messages của bag. Các state ghi được đều tracking. Median visibility 1,000 và depth coverage 0,983 mô tả phần nhìn thấy trong cảnh đó, chưa có occlusion stress test. Translation population std X/Y/Z lần lượt 7,01/1,17/1,95 mm. Rotation dispersion từ medoid p50/p95 1,286°/2,631°, không áp symmetry quotient. Throughput health median khoảng 2,759 fps. Tính availability dài hạn cần kể frame camera đủ điều kiện nhưng không có pose, thời gian gap/lost, và nhiều scene. [Summary JSON](../../g1_paper_experiments/experiment_data_g1_2026-10-23/rgbd_tracking_capture_001_2026-10-23/POSE_ANALYSIS_summary.json) · [Capture report](../../g1_paper_experiments/experiment_data_g1_2026-10-23/RGBD_SYNC_AND_TRACKING_2026-10-23.md).

### Chất lượng pose trước approach

K sai hoặc depth scale bias làm translation/projected mask thay đổi theo khoảng cách. Mesh scale/origin đổi vị trí mặt nắm trong hệ O dù ảnh còn fit. Che khuất làm thiếu bề mặt tham chiếu, tăng hệ quả của prior và ambiguity. Đổi góc camera/head giữa fit và deployment làm $T_{BC}$ sai. Latency và localization drift tiếp tục tác động stance. Thiết lập benchmark theo nhiều kích thước thùng, góc/cự ly, mức che, tốc độ và phiên source clocks. Log registered/reacquired cùng pose age lúc command, rồi so translation, rotation, ADD/ADD-S và grasp outcomes bằng reference độc lập. Cấu hình hiện tại chưa có tập đầy đủ cho đánh giá này.
