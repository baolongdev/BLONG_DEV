# RealSense RGB-D boot service and dashboard migration

For the complete FoundationPose box model, mask, pose, argument, and run-command
workflow, see `docs/FOUNDATIONPOSE_BOX_USAGE.md`.

## Result

`realsense_rgbd_service` is the only process that may open the head D435i. It
identifies the camera by factory serial `242322075905`, not by a volatile
`/dev/videoN` path. It runs indefinitely, checks for the camera every 2 s, and
survives the camera being absent during boot. DDS writers exist immediately.
When the camera appears, the service opens its native streams and retains
ownership even with no subscribers. Idle frames are drained and discarded;
alignment and image publication begin only on demand. JPEG encoding begins
only when the compressed-color topic has a subscriber; raw-only inference
does not pay its encode/decode cost.

Implementation:

- `src/realsense_rgbd_service/src/realsense_rgbd_service_node.cpp`
- `src/realsense_rgbd_service/scripts/run_realsense_rgbd_service.sh`
- `src/realsense_rgbd_service/systemd/realsense-rgbd.service`
- `scripts/foundationpose_dds.py`

The installed C++/ROS/OpenCV/librealsense dependencies on this Jetson are
sufficient. The service does not use Open3D, `pyrealsense2`, the ROS
RealSense wrapper, or Conda.

## Published interface

| ROS 2 topic | Direct DDS wire topic | Type | QoS | Payload |
|---|---|---|---|---|
| `/camera/aligned/color/image_raw` | `rt/camera/aligned/color/image_raw` | `sensor_msgs/msg/Image` | reliable, volatile, keep-last 1 | `bgr8`, no JPEG |
| `/camera/aligned/color/compressed` | `rt/camera/aligned/color/compressed` | `sensor_msgs/msg/CompressedImage` | reliable, volatile, keep-last 1 | JPEG, 424×240 |
| `/camera/aligned/depth/image_raw` | `rt/camera/aligned/depth/image_raw` | `sensor_msgs/msg/Image` | reliable, volatile, keep-last 1 | aligned `16UC1`, millimetres, 424×240 |
| `/camera/aligned/camera_info` | `rt/camera/aligned/camera_info` | `sensor_msgs/msg/CameraInfo` | reliable, transient-local, keep-last 1 | aligned/color intrinsics |
| `/camera/aligned/status` | `rt/camera/aligned/status` | `diagnostic_msgs/msg/DiagnosticArray` | reliable, transient-local, keep-last 1 | state, subscribers, FPS |

RGB and depth from one frameset have the same timestamp. Both images and
`CameraInfo` use `camera_color_optical_frame`: +X right, +Y down, +Z forward.
Depth zero is invalid; nonzero values are millimetres along camera Z.

The service requests native `YUYV` and `Z16` at 424×240@15 Hz. It performs
calibration-based depth-to-color projection and nearest-depth z-buffering on
the CPU. This avoids the broken CUDA processing blocks in this machine's
librealsense build. With no demand, native frames are discarded. With only RGB
demand, alignment is skipped. With raw RGB demand, YUYV-to-BGR conversion runs
but JPEG encoding does not. With only depth demand, all RGB conversion is
skipped. If both raw and compressed consumers exist, the service converts to
BGR once, publishes raw RGB-D first, and only then JPEG-encodes for the
compressed consumer. Dashboard JPEG work therefore does not delay the raw
inference path. Checking subscriber counts is cheap and does not involve image processing.
`hold_camera_open=true` is the production default. Set it false to restore the
older eight-second idle-release behavior.

## Build and install

```bash
cd /home/unitree/unitreeg1_ws
source /opt/ros/humble/setup.bash
colcon build --packages-select realsense_rgbd_service \
  --symlink-install --event-handlers console_direct+
```

Run these password-requiring commands in an interactive terminal:

```bash
sudo install -m 0644 \
  /home/unitree/unitreeg1_ws/src/realsense_rgbd_service/systemd/realsense-rgbd.service \
  /etc/systemd/system/realsense-rgbd.service
sudo systemctl daemon-reload
sudo systemctl enable --now realsense-rgbd.service
```

Check it with:

```bash
systemctl --no-pager --full status realsense-rgbd.service
journalctl -u realsense-rgbd.service -f
```

The wrapper resolves the interface carrying `192.168.123.164` on every
restart. If that address is not present, systemd retries after 2 s. Once DDS
is initialized, the C++ node stays alive and polls for USB camera presence
every 2 s. This handles both network-late and camera-late boot ordering.

Do not run `realsense-viewer`, the old dashboard V4L2 capture, or another
librealsense pipeline concurrently. Check ownership with:

```bash
sudo fuser -v /dev/video*
```

Whenever the camera is connected, the only expected owner is
`realsense_rgbd_service_node` (shown by `fuser` as `realsense_rgbd_`), even
with no subscribers. The status counters `native_frames_received` and
`idle_frames_discarded` should increase while idle, while `frames_published`
does not.

## Verify the service

```bash
source /opt/ros/humble/setup.bash
source /home/unitree/unitreeg1_ws/install/setup.bash
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
export ROS_DOMAIN_ID=0
export G1_NAV_DDS_INTERFACE=eth1
export CYCLONEDDS_URI=file:///home/unitree/unitreeg1_ws/src/g1_nav_bringup/config/cyclonedds_robot.xml

# Status does not enable JPEG conversion, alignment, or image publication.
ros2 topic echo --once /camera/aligned/status

# Either image subscription wakes it.
ros2 topic hz /camera/aligned/color/image_raw
ros2 topic hz /camera/aligned/color/compressed
ros2 topic hz /camera/aligned/depth/image_raw
ros2 topic echo --once /camera/aligned/camera_info --field k
```

Validated values were approximately 15.0 Hz for both streams and
`K = [302.6406, 0, 205.1144, 0, 302.5956, 126.0971, 0, 0, 1]`.

### Activate and verify the no-JPEG path

After rebuilding this package, restart the service once so systemd loads the
new executable:

```bash
sudo systemctl restart realsense-rgbd.service
systemctl --no-pager --full status realsense-rgbd.service
```

Check exact-stamp raw RGB-D alignment without loading FoundationPose:

```bash
cd /home/unitree/unitreeg1_ws
source /opt/ros/humble/setup.bash
source install/setup.bash

python3 scripts/test_rgbd_dds_sync.py \
  --rgb-transport raw \
  --duration 10 \
  --output inspection/rgbd_raw_alignment.jpg
```

While that diagnostic is running, status should show one raw subscriber and
no compressed subscriber:

```text
raw_rgb_subscribers: 1
compressed_rgb_subscribers: 0
```

In that state, `cv::imencode` is not called. A dashboard or other compressed
subscriber may still request JPEG concurrently without affecting the raw
topic's pixels.

## FoundationPose consumer

`scripts/foundationpose_dds.py` now defaults to the service's standard DDS
types and gets `K` from `CameraInfo`. This aligned source needs neither an RGB
crop nor manually entered focal lengths.

Smoke-test without loading the pose model:

```bash
cd /home/unitree/unitreeg1_ws
.venvs/foundationpose-jp5/bin/python scripts/foundationpose_dds.py \
  --rgb-transport raw \
  --dds-interface eth1 --inspect-only \
  --startup-timeout-ms 15000 --display-scale 2
```

Run pose estimation:

```bash
.venvs/foundationpose-jp5/bin/python scripts/foundationpose_dds.py \
  --rgb-transport raw \
  --dds-interface eth1 \
  --mesh /home/unitree/unitreeg1_ws/scripts/box.obj \
  --mesh-scale 1.0
```

This command opens a continuously updating OpenCV window. The magenta region
is the CAD silhouette projected from the current FoundationPose estimate; the
green cuboid and RGB axes update on every tracked frame. `latest_overlay.jpg`
is only the latest snapshot of that live window. Use `--pose-mask-alpha 0.4`
to make the mask stronger or `--no-pose-mask` to disable it. Do not pass
`--headless` or `--inspect-only` when a live window is wanted.

Use `--mesh-scale 0.001` only if OBJ vertices are still in mm. Registration
still needs an initial mask/ROI: FoundationPose is a pose estimator/tracker,
not a category detector. Temporary legacy rollback remains available:

```bash
.venvs/foundationpose-jp5/bin/python scripts/foundationpose_dds.py \
  --dds-schema legacy-dashboard --dds-interface eth1 --inspect-only
```

## Required dashboard/server migration

Dashboard repository:
`/home/unitree/ACLAB_DEV/BLONG_DEV/web_dashboard`

The dashboard must become a DDS subscriber. It must never call
`cv2.VideoCapture`, `OpenCvColorCapture`, `D435iHeadColorSource.enable()`,
`RealSenseD435iHub`, or publish `rt/dashboard/camera_rgb`. The service is the
single hardware owner and RGB-D publisher.

### 1. Add an aligned DDS cache

Add `backend/drivers/d435i_depth/aligned_rgbd_subscriber.py`. Use the tested
direct CycloneDDS definitions and decoding from
`/home/unitree/unitreeg1_ws/scripts/foundationpose_dds.py`:

- copy `RosTime`, `Header`, `CompressedImage`, `Image`,
  `RegionOfInterest`, and `CameraInfo`;
- subscribe via `ChannelSubscriber` to the three `rt/camera/aligned/...`
  image/info topics in the table;
- keep only the latest JPEG bytes, `uint16` depth array, `CameraInfo`, and
  timestamps under a lock;
- consider data live only while younger than the dashboard's `STALE_SEC`;
- initialize through existing `drivers.dds.ensure_factory(iface)` and
  `drivers.dds.entity_lock`;
- close all subscribers in `stop()`.

Do not decode/re-encode color for HTTP: `CompressedImage.data` is already
JPEG. Base64 those bytes for JSON and yield the same bytes for MJPEG. Decode
depth with:

```python
raw = bytes(message.data)
dtype = ">u2" if message.is_bigendian else "<u2"
depth_mm = np.ndarray(
    (message.height, message.width), dtype=dtype,
    buffer=raw, strides=(message.step, 2),
).copy()
depth_m = depth_mm.astype(np.float32) * 0.001
```

Expose a small compatibility interface:

```python
start(iface)
stop()
get_latest_jpeg()             # bytes | None
get_color_payload(meta=False)
get_depth_payload(meta=False)
color_mjpeg_frames()
get_status()                  # connected, age, shape, calibration
```

Those DDS readers are the demand signal that enables processing. For lowest
idle computation, create RGB/depth readers on the first HTTP/MJPEG viewer and
close them after the last viewer. The service continues holding and draining
the native camera streams, but stops JPEG conversion, alignment, and image
publication. For simpler code, dashboard readers may remain alive; that keeps
the requested processing active while the dashboard runs.

### 2. Replace D435i ownership

In `backend/drivers/d435i_depth/__init__.py`:

- remove D435i construction/imports of `RgbCameraHub`,
  `D435iHeadColorSource`, and `OpenCvColorCapture`;
- remove the `dds_publish` import and calls;
- create one `AlignedRgbdSubscriber` singleton;
- make `start(iface)` and `shutdown()` start/stop that singleton;
- make `get_color_frame()` and `color_mjpeg_frames()` use cached JPEG bytes;
- restore depth HTTP helpers only if needed, using cached aligned depth rather
  than `DepthStreamHub`;
- expose one fixed camera ID such as `d435i_head`; remove source switching.

The power endpoint must not control USB hardware. Remove
`POST /api/sensors/cameras/power`, or redefine it as "create/close this
dashboard's subscriptions". Other consumers can keep the camera active, so
call this state `subscribed`, not physical `powered`.

### 3. Remove legacy republishing

Never call `backend/drivers/d435i_depth/dds_publish.py`; otherwise the
dashboard consumes the new JPEG only to publish a duplicate. After migration,
archive these legacy interfaces:

- `rt/dashboard/camera_rgb`
- `rt/dashboard/camera_depth_raw`
- `g1_dashboard.msg.dds_.CameraFrame_`
- `g1_dashboard.msg.dds_.DepthRaw_`

### 4. Re-enable the isolated HTTP bridge

The current `backend/server.py` has `camera_supervisor.start(iface)` commented
out. Re-enable that block only after `camera_process.py` has become a DDS
subscriber. Keeping this bridge isolated remains sensible because JPEG,
base64, and MJPEG work stays outside locomotion's Python process, while it no
longer owns `/dev/video*`.

In `backend/camera_process.py`, update comments to say "DDS RGB-D cache" and
keep the lifecycle:

```python
d435i_depth.start(iface)
yield
d435i_depth.shutdown()
```

The main backend proxy helpers/routes in `backend/api/sensors_api.py` are also
commented out. Re-enable them after the isolated process works. Keep existing
loopback port `127.0.0.1:8091`.

### 5. Startup ordering

DDS discovery makes strict ordering unnecessary. If the dashboard has a
systemd unit, add only soft ordering:

```ini
[Unit]
Wants=realsense-rgbd.service
After=realsense-rgbd.service
```

Do not add `Requires=`. The dashboard should boot and report unavailable while
the USB camera is absent.

### 6. Dashboard acceptance checks

1. Start the service; verify its sole video owner is `realsense_rgbd_` even
   before image subscriptions.
2. Start the dashboard; verify no second process opens a video node.
3. Confirm color HTTP/MJPEG returns the service's 424×240 JPEG.
4. Confirm depth reports 424×240 aligned values with explicit mm/m units.
5. Confirm RGB/depth timestamps match and depth edges overlay RGB.
6. Stop dashboard and FoundationPose; verify the service still owns the video
   nodes, discards native frames, and stops publishing images.
7. Unplug/replug the camera; verify automatic recovery without dashboard
   restart.
8. Reboot once and repeat checks 1–6.

## Live validation on 2026-08-14

- C++ package built on Jetson/ROS 2 Humble.
- The earlier idle-release implementation left all video nodes free; it was
  subsequently replaced by permanent ownership with idle frame discard.
- RGB and aligned depth both measured approximately 15.0 Hz.
- `CameraInfo`, `16UC1`, 424×240, and 848-byte row stride were verified.
- Direct-DDS FoundationPose smoke test decoded 67,898 valid depth pixels,
  reported zero timestamp difference, and used DDS calibration.
- Subscriber shutdown stopped expensive processing; the production service
  now retains camera ownership by design.
- The exact clean systemd wrapper launched successfully.
- Installation into `/etc/systemd/system` is the only manual step because it
  requires the user's sudo password.
