# E — Logs and video

## New static rosbag

`static_observation_2026-09-14/` was recorded without sending any motion command.

- Duration: 11.444832656 s.
- Size: 303.1 MiB before archive compression.
- Messages: 28,483.
- RGB: 171 raw aligned frames and 171 compressed aligned frames.
- Depth: 171 aligned raw frames.
- CameraInfo: 172; camera status: 7.
- TF: 586 dynamic and 1 static message.
- Odometry: 580 `/dog_odom` and 586 `/odom`.
- Robot feedback: 11,921 `/lowstate` messages and 11,915 `/secondary_imu` messages.
- Safety: 1,145 `/g1/safety/status`; mux: 347 `/g1/velocity_mux/state`.
- Commands: 347 `/cmd_vel_selected` and 229 `/cmd_vel_safe` messages, all observed while stationary.
- FoundationPose: 22 status messages, zero pose and overlay messages because the service was `warm_idle`.

The recorder requested `/cmd_vel_alignment` and `/cmd_vel_nav_smoothed`, but neither was discovered during this capture, so they are absent from bag metadata. No `sensor_msgs/JointState` topic exists in the live graph; motor feedback is in Unitree `/lowstate`.

At capture time the mux reported navigation selected, source stale, output zero. The camera reported healthy streaming at 640x480, approximately 15.38 fps, with matching native timestamp domains and color-minus-depth about 0.122 ms.

## Existing videos

`legacy_rgb_depth/` contains two older VP9 WebM captures from 2026-08-20 (424x240): one RGB and one depth view. Their start filenames differ by roughly four seconds and ffprobe could not recover a duration, so they must not be treated as a timestamp-synchronized validation recording.

## Still missing

- A clearly labelled body-adjustment run.
- A capture showing FoundationPose degradation/loss and recovery.
- A synchronized active-alignment capture including state, nonzero command, mux/guard and resulting odometry.

