# G1 paper experiment preflight — 2026-10-20

Scope: read-only observation. No body, arm, hand or velocity command was sent.
This is a preflight, **not** a valid box-pose trial because the box/tag was
absent from the camera view.

## Live state observed

- Onboard D435i serial `242322075905`: active, aligned 640×480 RGB-D,
  service-reported approximately 15.05 native frames/s.
- FoundationPose: `model_state=warm`, `session_state=warm_idle`,
  `pose_valid=false`, `last_error=""`; no active pose session.
- Velocity mux: stale navigation source; `output_zero=true`.
- `/cmd_vel_safe`: all six Twist components zero in the sampled message.
- AprilTag reference node started in read-only mode. Its status was
  `valid=false`, `reason=TAG_NOT_FOUND` before and after this initial
  camera-only check. The operator subsequently placed the box; that later
  valid scene is recorded separately as `pilot_static_006_2026-10-20`.
- `rgb_snapshot.png`: the onboard camera currently shows floor and chairs,
  with no box or tag visible.

## Camera receive-side timing check

`measure_camera_latency.py` observed 97 RGB callbacks over 10.008 s:

- Observed callback throughput: 9.69 frames/s. This is subscriber throughput,
  not the camera service's native 15.05 frames/s.
- RGB source-stamp to subscriber callback wall time: mean 102.57 ms,
  median 102.00 ms, nearest-rank p95 110.87 ms, min 94.73 ms,
  max 120.58 ms.
- Current `CameraInfo` is in `camera_latency_summary.json`, including
  intrinsics, frame `camera_color_optical_frame`, distortion model and
  640×480 image size.

This camera-only number does **not** measure FoundationPose inference time,
end-to-end readiness latency or pose age at an arm command. The earlier pose
pilot's source-to-bag-record lag was much larger (typically 0.5–0.8 s).

## Software/config identity

- `/home/unitree/unitreeg1_ws` commit:
  `876d73cb424b8cc2d1cb891df3bd72de142f4830`; worktree clean at check.
- `foundationpose_dds.py` SHA-256:
  `512ed56beb44fd401a3f260bbcc657c7b7e0c7c4d39413134c6364c628fdab03`.
- `foundationpose_service.py` SHA-256:
  `ba6146ed7cde86e3c4f64560a1bf692b291e92f435704ed38772a606b8cf2ae5`.
- `reference_tag_box_front.yaml` SHA-256:
  `07d296fb18b18f2ba3a708f03dab9121fb74076ee7af46e93081b1b3f3e5fb3a`.
- `OUTCOME_LOCK.yaml` SHA-256:
  `c70d31de6568ae97e21508895ea4a77fbc19793e1999de1d9c0f1197dd2b4774`.

## Next valid test gate

Place the existing 355 × 235 × 145 mm box with the 130 mm AprilTag ID 0 in
the onboard camera's field of view while G1 remains stationary. Require
`/experiment/reference/status` to report `valid=true`, `reason=OK`, sufficient
tag size and low reprojection error. Then start a new, uniquely named static
trial, enable FoundationPose perception only, record source/publish times,
reference and status, and compute source-time-paired pose/latency results.
Do not reuse this failed-visibility preflight as a valid trial.
