# G1 alignment / grasp handoff — 2026-09-14

Snapshot taken on the robot at `2026-09-14T16:07:31+08:00`.

The folders follow the requested priority:

1. `A_robot_model/` — G1 29-DOF URDF, collision/visual meshes, hardware notes.
2. `B_calibration_object/` — live D435i CameraInfo, current provisional camera extrinsic, exact box CAD and grasp/alignment profiles.
3. `C_control_code/` — arm, waist/walk and Inspire RH56DFQ hand code/examples currently present on the robot.
4. `D_current_code/` — deployed ROS 2 alignment, TF/localization, mux/guard, robot interface, FoundationPose/dashboard adapters, launch/YAML/systemd configuration and local patches.
5. `E_logs/` — one new 11.44 s static rosbag plus two older RGB/depth WebM captures.

Important limitations:

- No Xacro or SRDF was found. The supplied URDF is the available `g1_29dof` model.
- The URDF represents fixed rubber-hand palm links, not the articulated Inspire finger geometry. It is therefore insufficient for finger/self-collision planning.
- No photograph showing the physical camera mounting position was found.
- `base_to_camera_*` is explicitly marked **PROVISIONAL** in the current configs, is not published in `/tf`, and has not been accepted as a physical hand-eye calibration.
- The exact box CAD is available and dimensionally consistent, but the graspability region and object-axis correction remain provisional.
- The new bag is a stationary observation. FoundationPose was `warm_idle`, so it contains health/status but zero pose and overlay messages. No robot motion was commanded while collecting it.
- No existing capture was found that clearly documents all three requested scenarios: body adjustment, tracking loss/degradation, and recovery.

Large weights, virtual environments, build/install trees, caches and whole third-party repositories are excluded.

