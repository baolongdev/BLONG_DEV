# A — Robot model and physical hardware

## Available

- Robot: Unitree G1 EDU, 29-DOF software model.
- URDF: `g1_29dof/g1_29dof.urdf`.
- Meshes: 36 STL files under `g1_29dof/meshes/`.
- The URDF contains 29 revolute joints and 37 collision elements. It also carries the official per-joint position, effort and velocity limits used by this project.
- Hands physically targeted by the running software: two Inspire RH56DFQ five-finger dexterous hands, six actuators per hand (`pinky`, `ring`, `middle`, `index`, `thumb_bend`, `thumb_rotate`). A reference product image is included as `RH56DFQ_reference.png`.
- Camera: Intel RealSense D435i, serial `242322075905`, operated at 640x480 and approximately 15 Hz by the deployed service.

## Model caveats / missing items

- No Xacro or SRDF was found.
- The URDF terminates the wrists at `left_rubber_hand` and `right_rubber_hand`; it has no Inspire finger links, joints or collision geometry.
- No photo of the camera mounted on the robot was found. The RH56 image is a hand reference only, not a camera-mount photo.

URDF SHA-256: `aaa1e33640109dadaaae8bd89707f31f3d2f4efed6f148283e30ff7e1ee22131`.

