# C — Working arm/body/hand control code

- `arm_ctrl/`: Unitree G1 EDU high-level arm actions, realtime `rt/arm_sdk` joint control, `/lowstate` feedback, waist lock/control and locomotion RPC examples. Joint/velocity limits and operational docs are included.
- `hand_ctrl/`: Python DDS controller and examples for two Inspire RH56DFQ hands on `rt/inspire/cmd` and `rt/inspire/state`.
- `DFX_inspire_service/`: actual serial-to-DDS bridge source plus `example/hand_example.cpp` and its deploy wrapper/service file. Build output is intentionally excluded.

Relevant revisions:

- `arm_ctrl`: `10335c7d4ac8f5a99c2709c4cc495889e62f3d64`, with one local modification in `arm_ctrl/joint_controller.py`; see `../D_current_code/patches/arm_ctrl_worktree.patch`.
- `hand_ctrl`: `94347b390e40db71e120414608bd220ac4370c6f` (clean).
- `DFX_inspire_service`: `d6c4eae9bc959990bf87c262f29f62142519e923`, with three modified source files and untracked deploy files; see `../D_current_code/patches/DFX_inspire_service_worktree.patch`.

No simulator scene was found. The active system is a hardware ROS 2/DDS deployment.

At snapshot time, `inspire-hand.service` was enabled but in an auto-restart failure loop. The source/examples are present, but the service state should not be interpreted as a successful live hand-control verification for this snapshot.

