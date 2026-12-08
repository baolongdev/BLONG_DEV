# Calibration RGB-D, camera–body, LiDAR và sai số cơ khí

> Cập nhật 2026-12-08 · CAL-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · EXPERIMENTAL · E04 chưa deploy

**English technical abstract.** Camera-to-body fits, TF parameters and physical end-effector error must be evaluated separately with independent spatial holdouts.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Hiệu chuẩn cần đi từ intrinsics tại lưới ảnh, extrinsic camera/body và LiDAR, tới offset tool, bản đồ và joint feedback. Những đường code này có profile khác nhau.

## 2. Cơ sở lý thuyết

Với T(B,C), T(C,O) và điểm o của vật, p(B)=T(B,C)T(C,O)o. Sai số hướng tăng sai số dịch tại khoảng cách lớn. Mô hình biến đổi có thể tốt trong fit set nhưng lệch ở vị trí holdout do survey sai hoặc thiếu đa dạng pose.

## 3. Kiến trúc và luồng dữ liệu

CameraInfo và depth → pose marker/thùng → fit camera-body offline theo log → holdout → nếu đạt tiêu chí thì maintainer xem xét profile. LiDAR tracking/body TF và IK tool offsets thuộc các nhánh cần xác nhận song song.

## 4. Hiện thực trong mã nguồn

Tool `camera_body_calibration.py` và docs mô tả dữ liệu tag/robot. `safety.yaml` cấu hình mount LiDAR. `alignment.yaml` chứa `base_to_camera_xyz/rpy`. Dashboard có biến đổi hướng và frame riêng trong `robot_frame.py`.

## 5. Giao diện và hợp đồng dữ liệu

| Input/Output | Đơn vị/hệ |
| --- | --- |
| CameraInfo K | Pixel ở lưới aligned color |
| Extrinsic translation/rotation | m/rad theo frame định nghĩa |
| Tool center/palm | Phải chỉ định mốc vật lý khi đo |
| CAL05 residual | mm, so với reference survey có độ không chắc chắn |

## 6. Cấu hình

Phân biệt `base_to_camera_xyz/rpy` checkout với candidate CAL05. Thay đổi head mount, tool, resolution hoặc máy cần kiểm tra lại biến đổi phù hợp.

## 7. Cài đặt và thực thi

Dùng tài liệu tool và dữ liệu offline để kiểm tra hợp đồng. Không áp candidate, reset TF, calibrate joint hay chỉnh robot trong audit.

## 8. Luồng vận hành

Lập mốc survey → ghi nhiều pose và stamp → fit → giữ holdout khác vị trí → ghi residual/timestamp → đánh giá fixture và độ không chắc chắn → duyệt trước deploy.

## 9. Kiểm thử và kiểm chứng

E04 có CAL05 median/p95 17,04/17,29 mm theo tổng hợp E03, hoặc 15,33/17,29 mm với ghép stamp sửa trên 88 frame tương quan. Candidate chưa validate, yaw chưa survey.

## 10. Xử lý sự cố

| Hiện tượng | Kiểm tra | Biện pháp |
| --- | --- | --- |
| Pose tay lệch dù IK hội tụ | T(B,C), size thùng, palm offset, backlash | Tách đo từng nguồn sai số |
| Lệch theo góc đầu | TF mount và thay đổi cơ khí | Thu đa góc có giám sát |

## 11. Hạn chế và phát triển

Hand-eye đa pose, joint calibration/thermal repeatability, map-to-robot survey và tool frame deploy còn NOT VERIFIED. Mỗi fit cần dữ liệu holdout độc lập và error budget.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Độ chính xác đầu tay phụ thuộc các phép biến đổi, dẫn đường và sai số cơ khí cộng dồn. Kết quả holdout hiện tại đánh giá candidate camera–body ở một điều kiện đo, chưa đủ để xác nhận extrinsic triển khai hoặc cấp quyền cho thao tác gắp.

## Hiệu chuẩn theo setup và lan truyền sai số

`camera_body_calibration.py` cung cấp hai nhánh fit. Các hàm đọc kiểm cặp pose ego/ref, rồi `fit_setup_weighted` cân nhóm setup trước khi tổng hợp. `fit_points_setup_weighted` giữ rotation theo fit cân setup rồi tính translation từ median tâm được survey ở body trừ rotation nhân median tâm trong camera. Kết quả rotation vẫn phụ thuộc yaw tham chiếu. Khi một setup có hàng chục frame tương quan, dùng frame count như số trial độc lập làm một setup được trọng số quá lớn. Reference tag, timestamp và mốc đo operator cần giữ cùng provenance. [Fit methods](../../g1_paper_experiments/tools/camera_body_calibration.py#L71).

Với $p_B=R_{BC}p_C+t_{BC}$, nhiễu nhỏ có độ lớn vị trí xấp xỉ bao bởi $\|\delta p_B\|\leq\|\delta t\|+\|p_C\|\|\delta\theta\|+\|\delta p_C\|$. Đại lượng góc tính rad, dịch tính mét. Vế hướng tăng theo lever arm nên một residual fit nhỏ ở một vị trí gần vẫn có thể đi cùng lỗi lớn khi đổi vị trí. Để đánh giá cả task còn thêm localization ở bước stance, solver target residual, tool offset, cơ khí và compliance dưới tải. Không cộng sai số bằng RSS nếu chưa kiểm độc lập/covariance hoặc nguồn chung dữ liệu.

| Kiểm chứng | Thiết kế cần có | Claim cho phép |
| --- | --- | --- |
| Pixel/depth | Board/geometry chuẩn ở nhiều khoảng cách, stream đúng profile | Bias camera theo vùng |
| Camera–body | Setup holdout, cả dịch và hướng được survey độc lập | Residual theo pose mới trong điều kiện đo |
| LiDAR–body | Nhiều góc đầu, ground landmark và mốc joint | TF mount error hay drift nếu được tách |
| Tool/palm | Mốc vật lý có quy ước, góc tiếp cận và sensor đo độc lập | Endpoint accuracy/repeatability |
| Map → stance → grasp | Pose map và body camera đồng bộ với contact | Phân tách sai số map, stance và grasp |

CAL05 candidate trong E04 có holdout vị trí mới nhưng yaw chưa survey và uncertainty operator đáng kể. Timing-corrected vẫn dùng mẫu tương quan. Lưu candidate với trạng thái unvalidated. Chỉ deploy khi tập holdout độc lập, giới hạn lắp đặt và quy trình quay lui đều được phê duyệt.

## 13. Tham chiếu và truy xuất

- [`g1_paper_experiments/tools/CAMERA_BODY_CALIBRATION.md`](../../g1_paper_experiments/tools/CAMERA_BODY_CALIBRATION.md)
- [`g1_paper_experiments/tools/camera_body_calibration.py`](../../g1_paper_experiments/tools/camera_body_calibration.py)
- [`g1_paper_experiments/experiment_data_g1_2026-10-21/calibration/CAL05_SPATIAL_HOLDOUT_REVIEW.md`](../../g1_paper_experiments/experiment_data_g1_2026-10-21/calibration/CAL05_SPATIAL_HOLDOUT_REVIEW.md)
- [`unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml`](../../unitreeg1_ws/src/g1_nav_bringup/config/safety.yaml)
- [`unitreeg1_ws/src/g1_box_alignment/config/alignment.yaml`](../../unitreeg1_ws/src/g1_box_alignment/config/alignment.yaml)
- [`web_dashboard/backend/drivers/robot_frame.py`](../../web_dashboard/backend/drivers/robot_frame.py)
