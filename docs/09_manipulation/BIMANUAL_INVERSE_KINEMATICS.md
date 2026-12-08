# FK, IK và mục tiêu hai tay từ pose thùng

> Cập nhật 2026-12-08 · MAN-01 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · EXPERIMENTAL · E03

**English technical abstract.** A numerical damped least-squares solver maps per-arm Cartesian targets to bounded joints, with bimanual targets derived from carton geometry.

[Chỉ mục module](../inventory/MODULE_INVENTORY.md) · [Bằng chứng](../inventory/EVIDENCE_INDEX.md)

## 1. Tổng quan module

Solver dùng mục tiêu XYZ hoặc orientation mode, với pipeline tạo mục tiêu hai tay từ 6D pose thùng. Tích hợp backend cho kịch bản có mode mở tay tiếp cận.

## 2. Cơ sở lý thuyết

FK nhân chuỗi joint từ vai đến đầu tay trên torso. IK xấp xỉ Jacobian J bằng sai phân, cập nhật Δq=(JᵀJ+λ²I)⁻¹Jᵀe. e là residual vị trí và orientation đã scale theo mode. Damping hạn chế bước gần singularity, nhưng không bảo đảm nghiệm.

## 3. Kiến trúc và luồng dữ liệu

Pose camera_T_object + extrinsic → hộp trong hệ robot → `box_grip_targets` tạo mục tiêu trái/phải → solve từng tay → residual/kiểm tra → preview hoặc quyền thực thi joint target.

## 4. Hiện thực trong mã nguồn

`_resolve_box_pose` lấy pose và biến đổi camera. `box_grip_targets` dùng cuboid/box size để tạo target. `arm_forward_kinematics` tính đầu tay. `_solve_from_seed` tính Jacobian số, clamp joint và giới hạn bước. `solve_arm_ik` so ứng viên theo residual, `solve_box_grip_ik` gộp hai kết quả.

## 5. Giao diện và hợp đồng dữ liệu

| I/O | Contract |
| --- | --- |
| Pose và box size | xyz m, rotation/rpy rad tại biên robot. Kiểm tra convention đầu vào |
| `point`, `axis`, `pose` | Position-only, trục công cụ X, orientation đầy đủ |
| `positionErrorM`, `orientationErrorRad`, `q` | Residual mô hình và góc giải, đơn vị m/rad |
| `POST /api/joints/pose-target` | Điểm vào actuator target riêng, qua controller/auth |

## 6. Cấu hình

| Parameter | Giá trị mặc định code | Tác động |
| --- | --- | --- |
| orientation_weight | 0,35 | Tỷ trọng định hướng |
| ε sai phân | 0,0001 rad | Ước tính Jacobian |
| Early stop position/rotation | 0,004 m / 0,035 rad | Tiêu chí vòng solve, khác gate phiên vận hành |
| Bước max | 0,18 rad | Giới hạn update số học |

## 7. Cài đặt và thực thi

Chạy phân tích offline trên pose đã ghi, so kết quả FK và duyệt pose. Việc gửi nghiệm xuống robot yêu cầu giám sát, phiên SDK hợp lệ, đánh giá clearance và tool offset đã xác nhận.

## 8. Luồng vận hành

Kiểm tra host pose và size → tạo target hai bên → kiểm tra residual và limits độc lập → xác minh vị trí cơ khí và clearance trước thực thi. Nếu không đạt, dừng chuyển trạng thái. Kiểm tra pose/frame/seed.

## 9. Kiểm thử và kiểm chứng

E03 có live IK preflight và retest trong điều kiện giới hạn, chưa có grasp/lift. Xem bằng chứng độ lệch tay thực đo theo từng trial. Residual solver không phải sai số cơ khí.

## 10. Xử lý sự cố

| Hiện tượng | Kiểm tra | Biện pháp |
| --- | --- | --- |
| Target ngoài workspace | Residual, limits, reach và frame | Điều chỉnh stance qua pipeline được duyệt |
| FK preview đúng nhưng tay lệch | Tool center, extrinsic, độ rơ | Đo mốc palm độc lập |

## 11. Hạn chế và phát triển

Solver tạo hai nghiệm riêng, không cung cấp xác minh toàn thân về va chạm, cân bằng, lực grasp hoặc replan khi trượt. Cần thu đo palm-time series và đồng bộ pose/lệnh/feedback.

## 12. Đoạn kỹ thuật dùng trong báo cáo

Nghiệm động học hai tay được tính từ hình học thùng và pose dự kiến của mỗi end-effector, dùng solver damped least squares có giới hạn khớp. Thử nghiệm cho phép đánh giá residual và vị trí tay ở vài trường hợp. Gắp, nâng và khả năng lặp lại vẫn cần phép đo tác vụ.

## So sánh hai đường giải và giới hạn chứng minh

`_resolve_box_pose` chuyển pose thùng theo camera/extrinsic và `read_box_size_m` tìm size phù hợp downstream. `box_grip_targets` tạo target riêng từng bên từ mặt đối diện. `arm_forward_kinematics` tính transform tool theo thứ tự kinematic chain. `_solve_from_seed` tính gần đúng Jacobian từng joint bằng nhiễu nhỏ, dựng residual vị trí và hướng theo mode, áp damping rồi giới hạn độ lớn bước và clamp. Khi mục tiêu nằm ngoài vùng tiếp cận, nghiệm vẫn có thể trả vector q bị clamp. Consumer phải đánh giá residual và gate thay vì kiểm có vector q.

| Biên nghiệm | Hành vi | Điều kiện chấp nhận cần thêm |
| --- | --- | --- |
| point | Residual chỉ XYZ | Palm orientation/clearance cần đánh giá riêng |
| axis | Chấm độ lệch hướng theo trục tool | Còn bậc tự do quay quanh trục cần xem va chạm |
| pose | Rotation log và vị trí | Sai lệch gần singularity, joint bounds và orientation weight |
| hai tay | Giải theo target từng bên rồi tổng hợp | Đồng bộ joint command và xác nhận cả hai palm |
| apply | Browser gửi pose-target, runner gọi driver | Ownership, trạng thái thân và mục tiêu dưới tải |

[Kinematics trong Python](../../web_dashboard/backend/drivers/box_grip_ik.py#L365) · [Vòng lặp và scoring](../../web_dashboard/backend/drivers/box_grip_ik.py#L449) · [Browser solver](../../web_dashboard/frontend/src/features/arm-ik/armIk.js).

Tại trial IK40MM-START-002, gate 40 mm/40° là điều kiện thử. Controller trả hoàn tất và operator ghi khe palm–thùng trái 12 mm, phải 8 mm. Do thiếu mốc thước 3D và input pose được lưu nguyên tử, giữ hai số đó là gap đến bề mặt. Mẫu pose sau dispatch không thay thế pose solver input. Kết quả phù hợp để thiết kế đo repeatability và đồng thời hai tay. Chưa có kết quả grasp/lift của trial. [Trial E03](../../g1_paper_experiments/experiment_data_g1_2026-10-23/IK_GATE40MM_STARTPOSE_TRIAL_002_2026-10-23.md).

## 13. Tham chiếu và truy xuất

- [`web_dashboard/backend/drivers/box_grip_ik.py`](../../web_dashboard/backend/drivers/box_grip_ik.py)
- [`web_dashboard/backend/drivers/joint_control.py`](../../web_dashboard/backend/drivers/joint_control.py)
- [`web_dashboard/backend/drivers/script_runner.py`](../../web_dashboard/backend/drivers/script_runner.py)
- [`web_dashboard/backend/api/joint_control_api.py`](../../web_dashboard/backend/api/joint_control_api.py)
- [`g1_paper_experiments/experiment_data_g1_2026-10-23/IK_DIMENSION_FIX_AND_LIVE_RETEST_2026-10-23.md`](../../g1_paper_experiments/experiment_data_g1_2026-10-23/IK_DIMENSION_FIX_AND_LIVE_RETEST_2026-10-23.md)

## Khởi tạo nhiều seed, fallback và hội tụ

Ở backend, `solve_arm_ik` ánh xạ controlled joint IDs sang index của tay. Các joint không được điều khiển giữ seed initial, các joint có effective span gần zero bị loại khỏi active set. Mỗi tay có bảy joint trong representation này. Initial Python bằng zero, kèm các seed elbow/shoulder xác định để thử các basin khác nhau. Đây là thủ thuật số cho bài toán nonconvex, không có bằng chứng tối ưu toàn cục hoặc warm-start cùng q thực. Ở mỗi seed, bước DLS giải subproblem xấp xỉ $\min_{\Delta q}\|J\Delta q-e\|^2+\lambda^2\|\Delta q\|^2$. Jacobian tính theo một frame và định nghĩa residual, dùng finite difference và scale orientation khi không phải point.

| Parameter ở `solve_arm_ik` | Giá trị default | Cách diễn giải |
| --- | --- | --- |
| damping | 0,055 | Tăng ổn định khi singular, có thể giảm tốc hội tụ |
| max_iterations | 140 | Vòng lặp tối đa mỗi seed, khác toàn thời gian caller |
| position_tolerance_m | 0,02 m | Default đánh giá success, có override ở caller |
| orientation_tolerance_rad | 0,15 rad | Default success với non-point, khác trial 40° |
| orientation_weight | 0,35 | Cân vị trí/hướng khi xếp hạng |

Khi nghiệm orientation-mode không đạt vị trí, solver thử point-only rồi chấm lại theo orientation ban đầu. Nếu đạt vị trí, có nhánh refine với orientation weight thấp hơn. Cuối cùng wrist-roll alignment có điều kiện khi các wrist pitch/yaw gần zero và joint đó được chọn. Nghiệm cuối được recompute FK/residual và trả `success`, q, joint IDs và diagnostics. Hai tay cùng xuất phát từ torso model nhưng backend không giải đồng thời biến waist hoặc contact-force constraints trong subproblem này. Khi một bên fail, hợp đồng caller phải giữ cả kết quả từng bên và chặn apply không phù hợp. [Solver backend](../../web_dashboard/backend/drivers/box_grip_ik.py#L523) · [Interactive IK](INTERACTIVE_IK_AND_ARM_APPLICATION.md).
