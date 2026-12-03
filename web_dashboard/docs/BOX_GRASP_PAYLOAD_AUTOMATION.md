# Automatic payload footprint for Box Grasp Pose

Executing the saved pose `box_grasp_pose` from the joint panel or a script
automatically prepares navigation for the carried box. Merely selecting a
dropdown value does not claim that a box has been grasped.

The shared joint-control worker performs these steps:

1. Mark payload navigation pending and cancel any managed navigation goal.
2. Complete the saved arm pose using the existing arm controller.
3. Apply the existing `carrying` footprint to both Nav2 costmaps and the
   cloud-filter footprint topic. Synchronize stored footprint parameters.
4. Clear stale costmap marks and wait for two fresh updates from each map.
5. Report the pose operation complete and allow subsequent navigation goals.

The carrying polygon extends 0.50 m forward, 0.25 m rearward, and 0.30 m to
each side of base_footprint, before the existing 0.01 m padding. These are the
configured profile dimensions; this change does not estimate box
dimensions from vision. The payload is treated as part of the robot envelope,
and its self-returns inside that envelope are filtered. Other obstacles and
full-footprint collision checking remain enabled. Inflation is not changed.

If pose execution is canceled, stopping navigation fails, or costmap setup
fails, the operation reports failure and further managed goals are blocked.
The joint panel displays the pending, ready, or failed state. Retrying the
named pose can recover, as can an explicit successful robot/carrying footprint
selection. Changing to another arm pose or releasing arm SDK control does not
automatically shrink the footprint: those actions do not prove unloading.

After putting the box down, press **Đã bỏ thùng · Đi không thùng** in the joint
panel. This explicit unloaded action cancels the managed goal, applies the
`robot` profile, refreshes both maps, and updates the displayed navigation
state. It does not command an arm pose or release the arm SDK. It rejects
concurrent arm transitions, and failed map setup keeps navigation blocked.
The corresponding API is `POST /api/joints/payload/unloaded`.

The backend ROS environment now resolves the sibling unitreeg1_ws workspace,
so it runs the updated helper rather than binaries in the older home checkout.

Validation: shared worker/API path, script pose integration, canceled/failed
grasp, failed map setup, navigation gating, explicit recovery, and profile
retention are covered by backend tests. ROS helper tests cover synchronization
and fresh-map waiting. The real helper was run successfully against connected
Nav2 using `--profile carrying --refresh-costmaps`; no arm pose was commanded
for deployment verification.

Deployment was performed after the operator confirmed the box was unloaded.
Backend and static dashboard were reloaded. Arm SDK is not automatically
re-engaged after the backend restart; engage it from the panel before the next
pose command. No locomotion goal is automatically resent after deployment.
