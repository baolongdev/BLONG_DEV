# Luồng tích hợp thùng carton và các điểm chuyển trạng thái

> Cập nhật 2026-12-08 · BOX-02 · Revision `290c1b0fc1d32f7da332255745079185e215e235` · PARTIALLY IMPLEMENTED · E02–E07

**English technical abstract.** The workspace contains supervised navigation, pose tracking, stance alignment and arm/attachment interfaces. End-to-end autonomous grasp, lift, transport and release remain unverified.

## Điều kiện và giao diện

Bên vận hành phê duyệt không gian, tải mẫu, map, nguồn điều khiển, framing và điều kiện dừng. Đánh giá từng bước theo đúng entry point. E02 là video/dữ liệu tĩnh, E05 là dry-run và E06 là probe riêng.

| Bước | Module/entry point | Điều kiện chuyển, timeout và xử lý lỗi | Trạng thái và bằng chứng |
| --- | --- | --- | --- |
| 1. Chọn mục tiêu | NAV-01 · map panel → `/api/navigation/goal` | Pose bản đồ, operator session và goal hợp lệ. Thiếu frame thì giữ tác vụ chưa phát | IMPLEMENTED E07 |
| 2. Đến khu vực | NAV-01 · NavigateToPose | Goal active, health/guard sẵn sàng. BT replan tối đa ba lần, đợi 1 s | IMPLEMENTED E06/E07 |
| 3. Dừng và xác nhận | MOT-01 · mux/odom | Goal terminal, lệnh mới bị chặn. Xác nhận stance thật ở vùng làm việc | IMPLEMENTED cấp logic. E06/E07 |
| 4. Tìm thùng | PER-02 · detector | Frame tươi, mask hợp lệ. Supervisor đặt acquire 20 s | EXPERIMENTAL E02 |
| 5. Ước lượng pose | PER-03 · register/track | CameraInfo/depth/mask, trạng thái valid và stamp | VERIFIED cho capture tĩnh E02 |
| 6. Đổi hệ tọa độ | BOX-01/MAN-01 · transform camera-body | Extrinsic đúng biến thể và TF cùng thời điểm. Fail khi pose không đủ điều kiện | IMPLEMENTED. Calibration còn E04 |
| 7. Căn stance | BOX-01 · `run_alignment` | Lấy mẫu ổn định sau mỗi correction. Stop/hủy và hoàn nguyên profile khi lỗi | EXPERIMENTAL E05/E06 |
| 8. Giải IK hai tay | MAN-01 · `solve_box_grip_ik` | Pose, size, mode và residual theo route. Loại nghiệm ngoài giới hạn | EXPERIMENTAL E03 |
| 9. Tiếp cận bằng tay | MOT-01/MAN-01 · target/pose điều khiển | Kiểm tra review, clearance và feedback. Không suy thành công theo residual | EXPERIMENTAL E03 |
| 10. Gắp/giữ | MAN-02 · Inspire/Power2 | Xác nhận contact/holding vật lý. Relay ON chỉ xác nhận kênh | PARTIALLY IMPLEMENTED E07 |
| 11. Nâng | MOT-01 · pose/sequence có giám sát | Kiểm tra tải, cân bằng, nhiệt và clearance. Evidence cần trial riêng | REQUIRES HARDWARE VALIDATION |
| 12. Vận chuyển | NAV-02 · profile mang tải | Costmap/cloud filter refresh. Xác minh vật thật và vùng mù | EXPERIMENTAL E06 |
| 13. Đặt | MOT-01 · pose qua operator nếu được duyệt | Xác nhận mặt đặt chịu tải và pose thật | NOT VERIFIED |
| 14. Release | MAN-02 + NAV-02 | Xác nhận khách quan thùng đã đặt. Sau đó xác nhận unloaded để refresh footprint | PARTIALLY IMPLEMENTED E07 |
| 15. Quay về trạng thái an toàn | MOT-01/SCN-01 · stop/release qua operator | Xác nhận không giữ thùng, không lệnh tồn và không chuyển động ngoài dự kiến | IMPLEMENTED primitives. Chuỗi cuối NOT VERIFIED |

## State machine tích hợp

Các trạng thái đến Alignment/IK mô tả luồng các module có thể được runner điều phối. Cổng xác nhận vật lý do người vận hành giám sát. Diễn tiến tự động task-level REQUIRES HARDWARE VALIDATION.

```mermaid
stateDiagram-v2
    [*] --> Goal
    Goal --> Pose : goal valid and safely stopped
    Pose --> Align : fresh valid pose
    Align --> Pose : correction and reobserve
    Align --> IK : within tolerance
    IK --> Confirm : bounded targets
    Confirm --> Carry : operator verifies holding and profile ready
    Carry --> Unload : operator verifies placement
    Unload --> [*] : stop and release confirmed
    Goal --> Fault : stop or terminal failure
    Pose --> Fault : invalid or timeout
    Align --> Fault : no progress or cancel
    IK --> Fault : rejected estimate
    Carry --> Fault : health or clearance lost
    Fault --> [*] : record evidence and keep safe state
```

## Sequence với quyền operator

```mermaid
sequenceDiagram
    actor Operator
    participant Runner as script_runner
    participant Nav as Nav2
    participant Pose as FoundationPose
    participant Align as box_alignment
    participant IK as box_grip_ik
    participant Arm as joint_control
    Operator->>Runner: start approved graph
    Runner->>Nav: dispatch goal
    Nav-->>Runner: terminal state
    Runner->>Align: run_alignment
    Align->>Pose: read fresh pose and status
    Align->>Nav: bounded axis correction
    Nav-->>Align: correction result
    Align-->>Runner: result or abort
    Runner->>IK: derive endpoint targets
    IK-->>Runner: bounded joint solution and residual
    Runner->>Arm: apply only on authorized path
    Arm-->>Operator: report state for physical confirmation
```

Demo thủ công dùng từng primitive có giám sát. Vận hành bán tự động dùng runner/feedback trong từng block và giữ các quyết định vật lý ở operator. Fully autonomous operation cần tiêu chí grasp/lift/place, ground truth và tập lượt thử theo manifest.

[Alignment](BOX_ALIGNMENT.md) · [IK](../09_manipulation/BIMANUAL_INVERSE_KINEMATICS.md) · [Payload](../07_navigation/COSTMAP_AND_CARRY_FOOTPRINT.md) · [Evidence](../inventory/EVIDENCE_INDEX.md).

## Trial contract để nối bằng chứng qua các bước

Lưu chung một `trial_id` cho pose nguồn, map/config hash, geometry target, các goal/cancel, lệnh joint, phản hồi q và snapshot trước khi ngắt actuator. Bất kỳ thay đổi frame hoặc re-registration nào trong trial cần marker riêng. Ghi `phase`, `owner`, thời điểm enter/exit, input ID, state và reason khi mất hold. Xác nhận vật lý được ghi độc lập cho chạm, giữ, nâng, mang, đặt, nhả.

| Cổng | Output phần mềm | Bằng chứng khác cần để chấp nhận |
| --- | --- | --- |
| Đến stance | Goal/correction success, pose residual | Survey body frame và mặt thùng ở cùng mốc |
| Đến pre-grasp | Hai q hợp lệ và controller finish | Palm/tool pose thực cả hai bên, clearance |
| Gắp và nâng | Command/relay confirmed, pose giữ | Contact/retention/clearance và không tuột trong cửa sổ xác định |
| Mang tải | Profile footprint ready, plan/guard healthy | Giữ tải qua chuyển động, vùng mù và obstacle thật |
| Đặt và nhả | Lệnh release, unlatch/costmap cập nhật | Vật tựa ổn định và robot lùi ra an toàn |

Khi failure đến sau `driver ok`, không sửa hồ sơ thành complete chỉ vì task UI success. Ghi đúng substep và điều kiện dừng. Trường hợp RX-06 có quan sát endpoint gap, chưa qua cổng gắp/nâng. [Sổ trial](../16_testing_validation/EXPERIMENT_REGISTER.md) · [Kế hoạch đánh giá](../16_testing_validation/EVALUATION_PROTOCOLS.md).
