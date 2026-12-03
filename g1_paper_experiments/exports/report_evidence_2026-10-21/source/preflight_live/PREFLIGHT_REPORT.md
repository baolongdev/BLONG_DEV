# Live preflight — 2026-10-21

This is a setup/diagnostic capture, not an evaluation trial. No arm or body motion command was sent.

## Initial live check

- `live_rgb.jpg` (640 × 480, source stamp `1792566856.037142862`, 07:14:16 UTC) showed the box/support but not AprilTag ID 0; the detector box touched the top image boundary.
- FoundationPose was started through the local service control socket and briefly tracked the box. Across five correlated retained frames, source-to-subscriber receipt was 620.5 ms median / 647.0 ms p95; FP cycle compute was 416.9/434.3 ms, YOLO inference 70.0/100.1 ms, and tracking inference 308.6/347.6 ms. This is inference-pipeline timing only, not decision-cycle latency.
- `base_footprint` to `camera_color_optical_frame` lookup returned unknown frames. The existing live-pose replay through the provisional camera mount rejected both palm targets at 203.5/238.3 mm position residual. No physical approach is authorized by this diagnostic.

## AprilTag reference check

After the user confirmed the tag was visible, `live_rgb_after_tag_confirmation.jpg` showed tag ID 0 and the box face together. A read-only AprilTag 36h11 detector was started on the D435i aligned color stream, using tag size 130 mm and the existing centered-tag box transform. It was stopped after the follow-up capture.

`ref_check_001_bag` covers 24.999 s. Its analysis is in `ref_check_001_analysis/`:

- AprilTag status: 73/147 messages valid (`OK`), 74/147 `TAG_NOT_FOUND`.
- FoundationPose: 20 valid pose messages; 50 status messages, of which 10 were valid/tracking and 40 invalid/reacquiring or lost.
- Source-time pairing with a 33 ms maximum skew and no interpolation produced 15 pairs; all 15 had identical RGB source timestamps. Five additional otherwise-valid FP messages were rejected for source skew.
- Across the 15 correlated frame pairs, translation disagreement was 8.55 mm mean / 11.21 mm p95; box-symmetry rotation disagreement was 1.13° mean / 1.63° p95. For the 14 pairs whose latest FP status at pose-record time was valid, the means were 8.83 mm and 1.08°.
- Median FP record-minus-source lag was 557.5 ms (p95 1188.6 ms, including one 2.37 s outlier); AprilTag status record-minus-source lag was 113.1 ms median / 126.4 ms p95. These are bag-record delays, not command-time pose age.

`ref_check_002_bag` covers a later 33.591 s segment. It contains 200/200 `TAG_NOT_FOUND` statuses and 66/66 FoundationPose statuses invalid/lost, with zero valid FP poses. The contemporaneous `live_rgb_end_check.jpg` shows the box and tag outside the camera view. There is no synchronized event marker explaining the scene change; preserve this as a setup/tracking-loss segment, not a static accuracy sample.

## Repeated static capture after setup was restored

The user restored the target view and requested a repeat. `ref_check_003_bag` covers 32.629 s. `live_rgb_retry_003.jpg` (about 67 s before recording) and `live_rgb_retry_004.jpg` (after recording) document the target view. The full tag and box face remained visible; partial people/clothing remained at image edges, away from the tag/box. The operator reported keeping the robot and box still. This was a read-only capture; no arm/body motion command was sent.

- AprilTag status: 193/193 messages valid (`OK`); 193 valid box-pose outputs.
- FoundationPose: 128 valid poses; 64/64 status messages valid and `tracking`.
- The 33 ms nearest-source-time rule produced 127 pairs; all 127 matched identical RGB source timestamps. One valid FP pose was excluded for source skew above 33 ms.
- Across these correlated pairs, translation disagreement was 6.75 mm mean, 6.72 mm median, and 7.06 mm p95. Box-symmetry rotation disagreement was 1.03° mean, 1.02° median, and 1.16° p95. Mean YOLO/CAD IoU was 0.854.
- FP bag-record-minus-source lag was 563.8 ms median / 657.2 ms p95; AprilTag reference lag was 110.1/121.9 ms. FP status age at pose-record time was 303.3 ms median / 508.0 ms p95. These are source-to-bag-record/status quantities, not command-time pose age or end-to-end control latency.
- The result is a usable single-arrangement static repeat for descriptive analysis, but 127 frames are correlated observations, not 127 independent trials.

## Interpretation and limits

- AprilTag and FoundationPose used the same D435i images. These numbers measure same-camera estimator disagreement against a fiducial-derived pseudo-reference, not independent ground-truth accuracy.
- The box pose depends on the assumed 130 mm tag size and the configured tag-to-box transform (tag centered on the 355 × 145 mm face). That placement was not independently surveyed during this capture.
- The 15 pairs from the first attempt and 127 pairs from the restored-view repeat are highly correlated frames from one setup; they are not 142 independent trials and cannot establish calibrated uncertainty or generalization.
- The later loss segment and the first segment's intermittent tag detection must remain visible in the report; do not filter them away when discussing reliability. The successful repeat is a separate, later segment and does not erase those losses.
- Camera-to-body TF remains unavailable and the provisional IK replay rejects both palms. No arm approach, grasp, stance comparison, or active-sensing action was tested.

## Next safe step

Use `ref_check_003_analysis/` as the current static comparison output, retaining the same-camera and single-arrangement limitations. For uncertainty calibration/generalization, collect independent placements and an independently surveyed reference. Physical arm tests remain gated on a validated camera-to-body transform and successful collision-aware IK/path checks; the current provisional live IK replay still rejects both palm targets.

## Stationary FoundationPose repeat and model audit (2026-10-21)

After the static FP/AprilTag comparison, a separate 20 s stationary tracking capture was taken in `../static_feedback_003/capture_002/`. It produced 46 valid FP poses, 39/39 sampled statuses tracking, mean mask/CAD IoU 0.918 and mean depth coverage 0.989. Adjacent-frame pose change was 0.193 mm mean / 0.367 mm p95 and 0.094° mean / 0.136° p95 box-D2 rotation. These are temporal deltas, not accuracy; the scene remained a single arrangement.

All 261 sampled `/cmd_vel_safe` twists were zero. The typed feedback capture received only one `/lf/lowstate`, secondary-IMU, and odometry sample, so it cannot establish a body/joint-motion trace. No dex3 motor samples arrived. FoundationPose was stopped after the recording and returned to `warm_idle`.

The current IK solver replay is in `ref_check_003_analysis/ik_replay_current_solver_20261021/`. Three representative paired frames failed both palms (about 313 mm left and 162 mm right position residual). The config values match the URDF mount arithmetic, but the bag TF has no D435/camera frame. Keep the extrinsic and IK output diagnostic-only; no physical approach was performed.

For the full cross-check, capture limitations, and next safe test, see `../NO_MOTION_DATA_REPORT_2026-10-21.md`.
