# Grasp stance alignment dry-run — 23/10/2026

After starting SLAM mapping, the safety adapter and velocity guard reported healthy. I launched the installed `g1_grasp_alignment` action server with its dry-run config (`dry_run=true`, `enable_motion_output=false`) and sent one `large_box_v1` goal with a 10 s limit.

Result from the action:

- State: `DRY_RUN`
- Proposed primitive: `yaw_right`
- Reported box state: `(x=0.540 m, y=-0.063 m, yaw=-0.227 rad)`
- Reported margin: `(-0.040 m, -0.013 m, -0.140 rad)`
- Executed primitives: `0`
- The node logged `DRY RUN (no Twist publisher)`; no body, arm, or hand command was sent.

This confirms that the current FoundationPose-to-stance-alignment dry-run path responds to one goal after SLAM comes up. The profile is provisional and the action does not execute arm IK or a two-hand pre-grasp. Treat this as a software preflight, not a B0 result or a physical alignment success.

## Repeat after the 11:30 live RGB-D capture

At 11:32, with the worker publishing fresh FoundationPose, I relaunched the
same dry-run node and sent one `large_box_v1` goal (`max_duration=10 s`,
`max_primitives=1`). It accepted the action and proposed `right` for the
reported state `(x=0.556 m, y=-0.089 m, yaw=-0.005 rad)`. Result was
`DRY_RUN`, `primitives_executed=0`; the process exited with its expected
non-success code because no physical primitive was executed. The launch was
stopped cleanly. No velocity, body, arm, or hand command was sent.

This is a second live perception→alignment-decision smoke test. The fixed
camera/body transform and grasp region in the profile remain provisional, so
`right` is only an algorithm output, **not an instruction to move G1** and not
evidence for B0–B4 or for an arm approach.
