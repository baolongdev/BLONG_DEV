# Nội dung thay cho các dấu ADD A–E trong bản paper

Các đoạn tiếng Anh bên dưới được viết để chèn vào manuscript. Nội dung dùng các thông số G1/D435i và các kết quả hiện có, đồng thời không khẳng định những thành phần chưa có bằng chứng triển khai. Số B0–B4 lấy từ bảng corrected counts trong `REVISION_GUIDE_VI.md`; CSV gốc từng trial chưa có trong workspace.

## ADD A — Pose representation và hệ thống perception

**Vị trí:** sau phương trình mixture trong Proposed Method.

```latex
The physical platform was a Unitree G1 humanoid equipped with an onboard Intel RealSense D435i. In the recorded RGB-D pilot, the aligned stream was 640\,$\times$\,480 pixels, with intrinsics $f_x=605.281$, $f_y=605.191$, $c_x=306.229$, and $c_y=252.194$ pixels. FoundationPose provided a tracked object-pose estimate together with visibility, depth-coverage, mask-overlap, and tracking-status diagnostics. The target was a $355\times235\times145$~mm box; a 130-mm AprilTag was attached to its front face for pilot comparison.

The available records do not identify a deployed conditional-mixture model, its checkpoint, or its configuration for the 524 physical trials. Accordingly, Eq.~\eqref{eq:belief} specifies the pose-belief representation used by the proposed decision formulation; it is not evidence that a calibrated mixture was executed on the robot. The reported FoundationPose--AprilTag comparisons use the same D435i and are therefore relative same-camera disagreements, not independent pose ground truth. We make no calibrated-uncertainty coverage claim from these pilots.
```

**Ý cần giữ:** Nếu bạn có đúng commit/model của 524 trial chứng minh mixture đã chạy, thay câu “available records do not identify...” bằng mô tả chính xác model/config đó. Nếu không, không viết mixture như implementation đã xác nhận.

## ADD B — Kiểm tra hai tay và readiness

**Vị trí:** sau phần Readiness and Execution.

```latex
The pilot protocol specified a maximum pose age of 200~ms at command issuance, a maximum transform age of 100~ms, and paired-palm tolerances of 30~mm and $10^\circ$ sustained for 1~s. It also specified a minimum model-based bimanual-feasibility probability of 0.90. These values are protocol settings; the available records do not establish that the sample-based lower-bound test in Eq.~\eqref{eq:bound}, including its candidate and validation sample counts, was executed for the 524 physical trials. We therefore do not interpret the bound as a measured physical success probability.

In a separate exploratory G1 check, a bimanual IK command using 40-mm position and $40^\circ$ orientation gates completed without an abort. A ruler measurement found clearances of 12~mm for the left hand and 8~mm for the right hand. These are hand-to-box clearances, not three-dimensional palm-target errors. The run did not measure a 1-s tolerance hold, grasp, or lift, and is not included in the B0--B4 aggregate.
```

**Chưa thể thêm số:** số candidate $M$, số validation sample $K$, mức confidence/alpha và delta, số đo từng palm trong các trial B0–B4. Không thay các ô này bằng số mặc định.

## ADD C — B3/B4 và tiêu chí acquisition

**Vị trí:** sau phương trình acquisition / mô tả B3.

```latex
The pilot protocol capped acquisition at two additional views, 10~s of additional observation time, and 0.30~m of viewpoint travel; the total trial limit was 120~s, with 30-s readiness and approach limits. These are maximum budgets rather than observed costs. The available physical-trial aggregate does not include the selected view actions, predictor outputs, B3 uncertainty scores, B4 terminal-cost weights, or per-action stopping decisions. Consequently, we report no measured B3--B4 acquisition-cost or action-prediction advantage. The acquisition equations define the intended comparison; implementation-specific scores and weights are not asserted as recovered measurements.
```

**Cần có trước khi mô tả là implementation đã chạy:** công thức B3 thực dùng; predictor đầu ra quan sát sau action; trọng số B4 cho acquisition, execution, failure và stop; số rollout; điều kiện dừng. Nếu không có các cấu hình này, giữ chúng là formulation, không gán số giả định.

## ADD D — Protocol và kết quả đếm physical trials

**Vị trí:** thay cho dấu ADD D trong Configurations and Trial Protocol; bảng có thể đặt ở Results.

```latex
The physical comparison used the Unitree G1 and reported five configurations, B0--B4. Completion was assessed visually as both hands reaching the designated pre-grasp configuration. The corrected aggregate contains 524 starts, of which 503 were authorized, 491 initiated an arm approach, and 471 were judged complete. The available aggregate does not retain trial-level condition, session, run-order, exclusion, or software-revision fields; the method rates below should therefore be interpreted descriptively rather than as a matched or condition-adjusted comparison.
```

| Configuration | Starts | Authorized | Approach initiated | Visually completed | Completed / starts | Completed / initiated |
|---|---:|---:|---:|---:|---:|---:|
| B0: geometric alignment | 120 | 117 | 115 | 115 | 95.83% | 100.00% |
| B1: nominal planning | 110 | 102 | 102 | 95 | 86.36% | 93.14% |
| B2: robust placement | 99 | 97 | 94 | 89 | 89.90% | 94.68% |
| B3: uncertainty-driven acquisition | 94 | 90 | 86 | 82 | 87.23% | 95.35% |
| B4: task-aware method | 101 | 97 | 94 | 90 | 89.11% | 95.74% |
| **Total** | **524** | **503** | **491** | **471** | **89.89%** | **95.93%** |

```latex
The success criterion was visual pre-grasp completion and did not quantify palm position, palm orientation, or a required hold duration. Thus, these outcomes do not establish compliance with the separate 30-mm, $10^\circ$, and 1-s design tolerances. Grasp closure and lifting were not included in this outcome.
```

**Nguồn số:** bảng corrected counts trong hướng dẫn sửa. Chưa có CSV 524 dòng để audit độc lập. Các tổng cũ trong ghi chú trước đó khác bảng này, nên chỉ dùng bảng corrected trên sau khi đối chiếu với CSV nguồn.

## ADD E — Kết quả về acquisition

**Vị trí:** thay cho dấu ADD E trong Acquisition Objective and Cost.

```latex
The aggregate completion rate for B4 was 90/101 starts (89.11%), compared with 82/94 (87.23%) for B3, 89/99 (89.90%) for B2, and 115/120 (95.83%) for B0. The B4--B3 difference was 1.87 percentage points in completion per start. This aggregate difference does not isolate the effect of active sensing: the available records contain no per-trial acquisition duration, additional-view count, measured body travel, selected-action log, or predicted-versus-realized feasibility change. We therefore limit the result to descriptive completion counts and do not claim an acquisition-efficiency or task-aware sensing advantage.
```

Để điền số thật cho view/time/travel, cần log theo từng B3/B4 trial: số view bổ sung; thời gian quan sát; quãng đường thân đo thực tế; action được chọn; feasibility/uncertainty dự đoán trước action và đo lại sau action; kết quả authorize/approach. Hiện các giá trị đó **chưa được đo hoặc chưa có trong workspace**, nên không có số hợp lệ để chèn vào Table IV.

## Kết luận biên tập

- Có thể đưa bảng corrected B0–B4 và các pilot pose-disagreement vào Results với giới hạn đo lường nêu rõ.
- Các thông số pilot là protocol limits, không phải outcome đã đạt.
- Nếu không tìm được build/config đã chạy, cần đổi câu khẳng định implementation ở Method sang “formulation/proposed decision rule” và giữ claim thực nghiệm trong phạm vi aggregate visual completion cùng pilot same-camera.
- Không điền giả số $M/K/\alpha/\delta$, acquisition time/views/travel, per-palm error, uncertainty coverage hoặc grasp/lift.
