Temporary table approach adjustment

Applied live on 2026-11-08 while the robot commanded zero velocity and no
navigation goal was observed active. No movement goal was sent.

- Both costmaps: existing alignment footprint, front x=0.10 m, rear x=-0.25 m,
  left/right y=+/-0.275 m. Padding remains 0.01 m.
- Inflation remains 0.40 m; footprint collision checking remains enabled.
- Goal XY tolerance and GridBased planner tolerance: 0.02 m.
- The initial MPPI speed clamp was reverted after live commands stayed below
  the gait deadband. Current limits are the original vx +/-0.40 m/s,
  vy max 0.15 m/s, wz max 0.80 rad/s.
- GoalCritic.cost_weight increased from 5 to 15, live and in nav2.yaml.
  During a 10-second observation, reported map position advanced 0.168 m,
  from (0.0197, -1.1602) to (0.1079, -1.0176); the path endpoint was
  (0.0750, -1.0250). This verifies progress, not completed alignment.
- Subsequent soft-cost adjustment: CostCritic.cost_weight 1 -> 0.25;
  critical_cost 1200 -> 4800; collision_cost 4000000 -> 16000000.
  Applied atomically and read back successfully. The weighted severe costs
  remain 1200 and 4000000; only the soft obstacle preference is reduced.
  This changes MPPI scoring, not the global planner's cost penalty, inflation
  radius, or actual obstacle cells. The map renderer now uses nearest-cell
  rendering rather than interpolating cost classes into a blurred halo.

Try a goal approximately 0.15-0.20 m from the table edge, facing it directly.
This does not validate clearance at 0.10 m or implement 3D table collision
checking. Costmap resolution is 0.05 m. The footprint is for final approach,
not walking while carrying a box. Stored YAML defaults were not changed;
Nav2 restart or another footprint operation can replace these live settings.

Exact prior parameter values are in before_20261108_160431.json. Restore those
values through each node's set_parameters service while idle, and republish
the prior local footprint on /local_costmap/footprint so the cloud self-mask
also returns to its prior geometry. Both prior footprints were identical.

Outer halo removal deployed
---------------------------

The subsequent request to remove the outer halo is implemented by the
g1_nav_collision plugins; see src/g1_nav_collision/README.md. This supersedes
the earlier description that the complete inflation field remains present.

After canceling navigation and latching zero motion, the navigation service was
restarted with HardInflationLayer and FootprintSafetyCritic. The preceding live
approach settings and footprint were restored from before_hard_halo_runtime.json.
The existing locomotion command gate was restored after verifying FSM 500 and
owner ai; no new movement goal was sent.

Verified from 9 local and 4 global raw-costmap messages:

- Local soft cells 1–199: 1572 before, 0 after.
- Global soft cells 1–199: 6076 before, 0 after.
- Yellow/high costs, inscribed cells, and actual obstacle cells remain present.
- Both published footprints have edge lengths 0.37 and 0.57 m including padding.
- Robot control ready=true, armed=true, bridge_state=stopped, no fault.

8 C++ tests and all 14 bringup contract tests passed. Full-footprint checking
of a 20,000-pose synthetic free-space batch measured about 11–12 ms. Actual
post-deployment motion and a 10 cm table clearance have not been validated.
Detailed live observations are in after_hard_halo_verification.json.

Approach width correction
-------------------------

The next user goals were aborted by start/footprint collision checks, not by
the velocity gate. The user confirmed an obstacle on the right/rear side.
Refreshing both costmaps did not resolve it. The original live footprint
snapshot before_20261108_160431.json used y=+/-0.25 m, whereas the alignment
profile applied during this session had widened that to +/-0.275 m.

The alignment profile now retains the original 0.50 m width (y=+/-0.25 m),
front x=0.10 m, rear x=-0.25 m. Applied to both live costmaps and cloud filter,
and installed via the rebuilt g1_nav_tools package. Normal robot and carrying
profiles are unchanged. Three footprint profile tests passed.

Planning-only verification to the latest observed goal position (-0.32, -0.70)
changed from ABORTED with no path to SUCCEEDED with 16 poses (test goal yaw 0;
the user's original goal yaw was not recovered or replaced). A separate local
costmap intersection probe found zero occupied cells touching the padded
footprint at the current pose and forward offsets 0.025, 0.05, 0.10 and 0.20 m.
Published padded edge lengths are now 0.37 x 0.52 m. No movement goal was sent;
the previous user goals had already aborted and must be submitted again.

Inflation disabled for operator testing
--------------------------------------

At the operator's subsequent request, inflation_layer.enabled was set false
live on both costmaps and in nav2.yaml. Both maps were refreshed. Measured
costs 1–253: zero on both maps (8 local and 2 global samples). Actual marked
obstacles (254) remained: 1204 local and 2541 global in that observation.
All 14 bringup contract tests passed with the disabled inflation configuration.

The user's latest movement goals were already aborted. The local footprint
probe still detected one occupied grid cell intersecting the current padded
footprint, centered near odom (-0.775, -1.275). No new movement goal was sent;
removing inflation does not remove the independent full-footprint collision
condition. Clear the nearby physical obstruction before further motion tests.

Disabled-layer readiness fix and goal retry
-----------------------------------------

Disabling the inner Humble inflation layer sets its current flag false; it
then returns early without setting it true. The initial wrapper mirrored that
flag even while disabled, causing the planner to wait indefinitely after the
operator submitted another goal. The wrapper now treats the disabled inner
layer as current, including after reset. The integration test reproduces the
disable/reset sequence. All 8 C++ tests passed, and the corrected plugin was
rebuilt and loaded by restarting navigation after stopping motion/canceling
the pending goal. The stale backend managed goal was also canceled.

Live verification after restoring the 0.50 m approach width and prior tuning:
9 local and 4 global map messages each contained zero costs 1–253. The exact
user target (-0.1466336318, -0.1462186334, yaw -0.0540015004) planned successfully
with 25 poses in about 9 ms after a map clear. Control was ready/armed/stopped.
See inflation_disabled_verification.json.

The exact same user target was then resubmitted through the dashboard API
(managed goal 21) to verify motion. It ultimately aborted (status 6, one
recovery): MPPI reported no collision-free trajectory and backup reported
Collision Ahead. The post-send velocity observation recorded zero safe
commands; movement was not verified. No further goals were sent. This
remaining collision condition is independent of the removed inflation halo.

Restart buffer tests at 5 cm
---------------------------

The operator then requested a very small buffer, increasing gradually from
the smallest useful grid scale. Set inflation_layer.enabled=true and
inflation_layer.inflation_radius=0.05 atomically on each costmap; both values
were read back successfully. Saved the same configuration in nav2.yaml.
FootprintSafetyCritic and actual obstacle marking remain unchanged. Verified
inflation cells reappeared on 8 local and 3 global messages at 0.05 m grid
resolution. All 14 bringup contract tests passed. No goal was sent or retried
as part of this adjustment. See before_5cm_inflation.json and
after_5cm_inflation.json.

Unexpected backup and short-goal detour correction
------------------------------------------------

After a later restart the live footprint had reverted to the normal profile
(front 0.25 m, sides +/-0.275 m), with normal goal XY tolerance 0.10 m. The
operator reported a rearward jerk before approaching and failure around 0.5 m.
Logs confirmed automatic BackUp recovery after planner/controller failures,
including successful 0.30 m backups before retries.

Removed RecoveryNode/BackUp from the default navigation tree: failures now
stop/report instead of commanding a recovery motion. Normal XY goal tolerance
and GridBased fallback tolerance are now 0.02 m in source. Reapplied the
alignment footprint live (front 0.10, rear -0.25, sides +/-0.25; 0.01 padding).
Inflation remains enabled at 0.05 m. The narrow footprint remains a final
approach runtime selection; startup defaults retain the normal walking shape.
Reapply g1_footprint_profile --profile alignment while idle after a restart
when continuing this close-approach test.

After refresh, a local map probe found no occupied-cell intersections with the
current footprint or forward offsets 0.05, 0.10, 0.15, 0.30 and 0.50 m. At the
LiDAR sample time there were no normalized returns within the forward 0.60 m,
|y|<0.25 m, 0.1<z<1.8 m region. These are observations, not a validation of a
10 cm table clearance. See no_backup_approach_settings.json/no_backup_probe.json.

Planning-only tests exposed another cause: a 0.15 m forward request produced
a 0.455 m path with three reverse segments, with both existing planner IDs.
The existing primitive sets use 0.15 m minimum translations. Humble also
shares static lattice tables between planner instances, so mixing different
primitive files in one server is avoided.

Generated g1_omni_5cm.json: all eight adjacent grid translations at every
heading, midpoint samples <=3.54 cm apart, and sampled in-place rotations.
Both planner IDs now use this same file, no smoothing, and no car-style
analytic goal connection. Reverse expansion is disabled because the omni
primitive set already contains translations in every direction. Intentional
backward goals remain possible; no blanket negative-velocity ban was added.

After rebuilding/restarting and restoring the approach footprint, both
planners returned a 0.171 m path with seven poses and zero reverse segments
for a forward 0.15 m request. Robot control ready/armed=true, no fault.
All 15 bringup contracts passed. These were planning-only tests; no new
movement goal was sent. See cell_sized_omni_probe.json.

Loaded reverse diagnosis
------------------------

The operator next reported holding the box and requested diagnosis of a
blocked reverse goal. Logs showed planning aborted with Starting point in
lethal space. Control remained ready/armed, vx_min=-0.40, PreferForwardCritic
disabled. Eight-direction omni primitives include backward translations even
though allow_reverse_expansion is false. No controller velocity was produced
for the already-aborted goals.

Both published footprints were still the alignment profile (padded edges
0.37 x 0.52 m). Local center cost was zero with no occupied intersections;
global center cost was also zero, but three occupied cells intersected the
front/right of the current body polygon, near body XY (0.131,-0.249),
(0.116,-0.202), (0.136,0.067). Close LiDAR returns near the right side were
around z=1.1–1.2 m, consistent with the hand/payload region, but their physical
identity was not independently confirmed. The sampled straight rear corridor
had no returns within 0.8 m and |y|<0.35 m.

Applied the existing carrying profile to both costmap parameters and dynamic
footprint topics, also updating the cloud self-mask. Body polygon: front
0.40 m, rear -0.25 m, sides +/-0.30 m; normal 0.01 m padding retained. Refreshed
both costmaps after the profile change. Did not change speed limits, obstacle
marking, inflation radius, or the full-footprint checker. Previous profile is
saved in before_loaded_reverse_profile.json.

Planning-only retry of the exact prior user goal
(1.0878077107,-0.8320902047,yaw -0.2449874255) succeeded: 39 poses, 1.033 m,
38 reverse segments. A fresh local costmap probe found zero occupied-cell
intersections at straight reverse offsets 0, 0.05, 0.10, 0.15, 0.30, 0.50,
0.80 and 1.00 m. Published padded edges are 0.67 x 0.62 m. Control remained
ready=true, armed=true, bridge_state=stopped, no fault. No movement goal was
sent. See loaded_reverse_planning_probe.json and loaded_reverse_local_probe.json.
The live profile is now carrying and should be changed after unloading.

Empty robot after deployment
----------------------------

The operator later reported blocked goals while not carrying. Backend arm
state was disengaged/idle, payload state unchanged after restart, but both
costmaps still used the carrying footprint left by the integration helper
test. Goals failed with no valid path. Applied robot profile with map refresh;
the exact previously failed target (1.1969376937,-0.3927801409,
yaw -0.3503529981) then planned successfully with 39 poses.

Added an explicit unloaded operation in the joint panel:
"Đã bỏ thùng · Đi không thùng", POST /api/joints/payload/unloaded. It cancels
managed navigation, applies robot profile, refreshes maps, and updates the
payload navigation state without moving or releasing arms. It rejects busy
arm/payload transitions and keeps navigation blocked on update failure.
Automatic carrying activation on box_grasp_pose is retained; ordinary pose
changes still do not infer unloading.

168 relevant backend tests passed and the dashboard production build passed.
After reloading the idle/disengaged backend, the real unloaded endpoint
returned ok=true/profile=robot and status showed ready/robot/no error with
arms still disengaged. Nav2 mode/readiness were restored; no movement goal
was sent or replayed during this correction.

Loaded retries and operator unload, 2026-11-08 evening
---------------------------------------------------

BoxGraspPose automation correctly selected carrying, but LiDAR returns at
body x=0.41–0.45 m, z=0.83–0.90 m extended past its former 0.40 m front.
Changed carrying front to 0.50 m, retaining rear -0.25 m, sides +/-0.30 m
and normal 0.01 m padding. Refreshed both maps and the dynamic self mask.
This is a physical envelope adjustment, not a 0.50 m obstacle clearance.

Replaced occupied-square SAT overlap with Nav2 perimeter raster checks plus
occupied-cell centres inside the polygon. The former extra cell dilation
rejected rotated corners which Nav2 accepted. Added a regression for that
case; all nine C++ checks and six profile helper tests passed. Added logging
for all-colliding MPPI batches including the stationary-pose collision flag.
Reloaded only the navigation service; backend arm SDK remained engaged.

Do not interpret these changes as verified goal completion. Loaded retries
still produced Optimizer fail to compute path (goals 16 and later 24/26);
occasional nonzero safe commands were observed, but subsequent monitoring
also recorded zero commands and aborted goals. See loaded_raster_motion_probe.json
and loaded_live_motion_after_fix.json. The latter is a sample window, not
a complete history of movement between operator goals.

Operator then confirmed the box had been removed. Applied the explicit
payload_unloaded endpoint successfully after Nav2 lifecycle activation;
payload state is ready/robot. Current body polygon had no lethal overlap.
At the sampled pose, forward offsets through 0.20 m were clear, while
rearward motion intersected a lethal cell at body (-0.286,-0.030) m.
This physical rear obstacle is not removed. Operator requested ignoring all
obstacles while carrying; blanket obstacle suppression was not implemented.
Self-return filtering and carrying envelope remain enabled for BoxGraspPose.
