# RealSense box pre-grasp plan for Unitree G1

## What the prototype does

`scripts/realsense_box_grasp.py` opens one RealSense directly through USB,
aligns depth to color, and searches a bounded depth range for rectangular plane
segments. It removes successive RANSAC planes, so the large table plane can be
rejected while a smaller, nearer, rectangular box-top plane is retained.

For the best valid box face it estimates a camera-frame box pose and two
bilateral pre-grasp poses, named `hand_a` and `hand_b`. (A camera-only detector
cannot safely assign the robot's anatomical arms.) It scores both opposing
rectangle-edge pairs from the metric depth discontinuity and straddles the pair
whose weaker edge has the largest median depth jump. This favors the visible
left/right box sides in a front view instead of blindly using the shorter
rectangle dimension. The selected edges are magenta and the hands' +X axes
point inward. The OpenCV view draws RGB axes (X red, Y green, Z
blue), the accepted contour, box dimensions, and depth. JSON poses are printed
at 1 Hz in `camera_color_optical_frame` using ROS quaternion order `x,y,z,w`.

This tool does **not** command either hand or arm. A top face alone does not
reveal the box bottom, side clearance, mass, or grasp stability, so its output
must be treated as a pre-grasp hypothesis.

## Run it from dashboard DDS (recommended)

The default mode does not use ROS 2 and does not open the RealSense USB device.
It subscribes directly with `unitree_sdk2py` to the dashboard's bare DDS topic
`rt/dashboard/camera_depth_raw`, decodes its metric float32 depth grid, and
shows the detector in OpenCV:

```bash
python3 scripts/realsense_box_grasp.py \
  --source dds \
  --min-depth 0.35 --max-depth 1.20 \
  --min-box-side 0.05 --max-box-side 0.45 \
  --grasp-clearance 0.06
```

The robot-LAN interface carrying `192.168.123.x` is auto-detected. Override it
with `--dds-interface eth1` if necessary. This mode needs `cyclonedds` and
`unitree_sdk2py`, but it does not need `rclpy`, ROS message packages, or
`pyrealsense2`.

The present dashboard message does not carry calibrated intrinsics. The script
therefore approximates them from the configured D435i field of view. For metric
pose acceptance, either pass calibrated DDS-grid values with `--fx --fy --ppx
--ppy`, or extend the publisher with calibration metadata. The current
dashboard pipeline produces a 106x60 grid because of its decimation and DDS
stride settings; DDS-specific detector defaults account for that low
resolution.

## Run it directly from USB (legacy mode)

The machine currently has Python 3.10, `pyrealsense2`, NumPy, and OpenCV
installed. Run from the workspace in a graphical session:

```bash
python3 scripts/realsense_box_grasp.py --list-devices

python3 scripts/realsense_box_grasp.py \
  --source usb \
  --serial REPLACE_WITH_SERIAL \
  --min-depth 0.35 --max-depth 1.20 \
  --min-box-side 0.05 --max-box-side 0.45 \
  --grasp-clearance 0.06
```

Press `q` or Escape to exit. Use `--roi x0,y0,x1,y1` to exclude the G1 body,
floor, or image borders. Values are normalized image coordinates.

Startup is deliberately fail-fast:

- no enumerated camera is an error;
- an unknown `--serial` is an error;
- multiple cameras without `--serial` is an error;
- stream startup failure (including an occupied camera) is an error;
- failure to receive the first frame within the startup timeout is an error;
- loss of frames or USB disconnection while running is an error.

## Commissioning sequence on the G1

1. **Bench-test acquisition.** Connect the camera directly to a known USB 3
   port, stop `realsense-viewer` and any RealSense ROS node, list devices, and
   verify 640x480 at 30 Hz for at least ten minutes. USB hubs and marginal
   cables commonly cause intermittent depth loss.

2. **Mount and constrain the workspace.** Rigidly mount the camera, measure a
   conservative reachable volume for both arms, and encode it first with
   `--roi`, `--min-depth`, and `--max-depth`. These checks only constrain camera
   optical Z; the later ROS node should also gate X/Y/Z in `base_link`.

3. **Tune without robot motion.** Put representative matte boxes on the table.
   Tune `--plane-tol` (start at 8 mm), box side limits, pixel area, and
   rectangularity. Test an empty table, hands in view, shiny/black boxes,
   partially occluded boxes, and objects at both depth boundaries. Empty-table
   and ambiguous scenes must produce no pose.

4. **Calibrate camera-to-robot TF.** Perform an eye-to-base calibration and
   publish a static transform from the G1 base frame to the camera mount. Check
   it with multiple known points across the full workspace; do not infer this
   transform from the mechanical drawing alone. Transform both poses from the
   RealSense optical convention (+X right, +Y down, +Z forward) into the arm
   planning frame.

5. **Wrap as a ROS 2 perception node.** Preserve this detector as a testable
   core, but replace JSON with a stamped box pose and two candidate pose
   topic. Add temporal stability (for example, 8 of 10 consistent frames), a
   covariance/quality score, TF lookup at the image timestamp, and stale-output
   invalidation. Assign candidates to the anatomical arms only after converting
   them into the G1 base frame. Never latch an old grasp after camera loss.

6. **Add geometric safety gates.** Before planning, require both pre-grasps and
   approach paths to be inside their respective arm workspaces, above the
   fitted table, free in the depth cloud, separated from the robot body, and
   consistent with configured hand opening. Estimate table height separately
   so box height and side grasp height can be validated.

7. **Integrate one arm at a time, attended.** Start with motion disabled and
   visualize transformed poses in RViz. Then execute only a pre-grasp to a
   large clearance with low speed/force limits and an operator stop. Validate
   single-arm behavior before enabling synchronized bilateral motion. Keep the
   existing navigation velocity forwarding disabled during manipulation tests.

8. **Promote only after recorded trials.** Record RGB, depth, camera info, TF,
   candidate poses, rejection reasons, joint states, and planner results. Define
   acceptance thresholds for false positives, pose error, disconnect handling,
   and collision-free planning before allowing any close-and-lift action.

## Important algorithm limits

- The nearest accepted rectangular plane is assumed to be a box top; it is not
  semantic box recognition.
- A box whose top is coplanar with clutter, strongly reflective, too occluded,
  outside the configured size/depth range, or touching the ROI border is
  intentionally rejected.
- The two returned poses are symmetric geometric suggestions. G1 joint limits,
  self-collision, environment collision, hand type, and reachability are not
  considered by this standalone script.
- For reliable manipulation, add temporal filtering and a robot-frame 3D
  collision/reachability stage rather than loosening these perception gates.
