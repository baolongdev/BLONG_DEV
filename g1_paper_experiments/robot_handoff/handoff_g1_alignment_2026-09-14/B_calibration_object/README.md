# B — Calibration and object model

## Camera intrinsics

`camera_info_live.yaml` is a live sample from `/camera/aligned/camera_info` for D435i serial `242322075905`, 640x480. The deployed C++ RealSense service reads factory depth/color intrinsics and depth-to-color extrinsics from librealsense, aligns depth into the color grid, and publishes the color-grid `CameraInfo`.

Optical-frame convention is ROS/OpenCV: +X right, +Y down, +Z forward. FoundationPose publishes `camera_T_object` in `camera_color_optical_frame`.

The script `test_realsense_rgbd_alignment.py` documents and exports the factory calibration, including native depth/color intrinsics, depth-to-color extrinsics and depth scale.

## Camera-to-body extrinsic

Current configs contain:

```yaml
base_to_camera_xyz: [0.0536635, 0.01753, 1.26073]
base_to_camera_rpy: [0.0, 0.8307767239493009, 0.0]
```

These values are marked **PROVISIONAL** in both alignment profiles. At snapshot time, neither `base_footprint -> camera_color_optical_frame` nor `robot_center -> camera_color_optical_frame` existed in the live TF tree. The project README explicitly lists the actual pelvis-to-camera transform as an outstanding calibration unknown. Do not treat these numbers as an accepted hand-eye calibration.

## Exact box model

- Dimensions: X length 0.355 m, Y width 0.235 m, Z height 0.145 m.
- Origin: geometric center.
- Axis convention: +X along 355 mm length, +Y along 235 mm width, +Z along 145 mm height.
- `box.obj` contains vertices in metres; runtime uses `--mesh-scale 1.0`.
- OBJ SHA-256: `5e68b3c046071917ba7d5dadd27dda695478ad17beece0b01fa0ef6cb6eacb48`.

`box.obj`, `box.mtl` and `box_texture.png` are the model used by the active FoundationPose worker.

## Grasp targets

- `grasp_profiles.yaml` provides a provisional `large_box_v1` admissible region: x 0.42–0.50 m, |y| <= 0.05 m, |yaw| <= 0.0872665 rad.
- `realsense_box_grasp.py` can generate camera-frame paired hypotheses `hand_a` and `hand_b`, but its own documentation says they are pre-grasp hypotheses and are not transformed into a validated robot/palm planning frame.
- There is no proven paired palm target in the current deployed grasp-alignment node. The profile and `object_z_correction_rad = pi/2` still require physical validation.

