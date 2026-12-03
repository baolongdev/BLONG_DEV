Discrete close-approach costs
============================

`HardInflationLayer` wraps Humble's inflation implementation and clears costs
1 through 199 after each update. Yellow/high costs 200–252, inscribed cost 253,
lethal obstacles 254, and unknown cells 255 are preserved. This changes the
costmap used for navigation, not only its visualization. `minimum_cost` is a
configuration-time parameter (default 200, range 1–253).

The current operator testing configuration disables inflation with a 0.0 m
radius and explicit 0.0 m footprint padding on both maps. Bypassing the empty
inflation operation avoids Humble leaving a refreshed map non-current. This removes additional
clearance while retaining the physical robot/payload polygon and protective
stop zone. The preceding configuration used a 0.05 m inflation radius. Disabling and clearing the
wrapped layer must leave it current; otherwise Humble's inner disabled
inflation flag can make the planner wait indefinitely. The wrapper explicitly
handles disabled and zero-radius inflation as current. Integration tests
cover repeated zero-radius resets while retaining lethal obstacle cells.

The wrapper intentionally does not inherit InflationLayer. Smac's standard
inflation-based shortcut would be incorrect for a truncated cost field; with
this wrapper, Smac falls back to its footprint checks. The resulting "No
inflation layer found" warning refers to the optimization, not a missing map.

Local MPPI must use `FootprintSafetyCritic` instead of Humble's `CostCritic`.
The new critic checks every sampled footprint, including free-center poses
and occupied cells entirely inside the footprint. It uses Nav2's Bresenham
perimeter rasterization plus occupied cell centers inside the polygon. This
keeps planner/controller grid semantics consistent: treating every occupied
cell's whole square as extra obstacle dilation falsely blocked rotated corners
which Nav2's planner accepted. Out-of-map footprints and
unknown cells on a known-space local map are rejected. It retains the existing
`FollowPath.CostCritic.*` scoring parameters for dashboard compatibility and
checks the entire polygon independently of the cost at its center.

These plugins remove the outer cost preference; they do not make an occupied
footprint traversable, implement tabletop height clearance, or guarantee that
a goal 10 cm from a table is reachable. The configured physical footprint and
padding still constrain approach distance. Test a final approach before use
while carrying a payload, and select the carrying footprint for payload travel.

Validation
----------

The C++ tests cover truncation, retained obstacles/unknown cells, free-center
collisions, enclosed obstacles, rotation, raster boundary cells, the rotated
corner false-positive regression, unknown/map
bounds, plugin loading, actual inflation output, actual critic scoring, and a
20,000-pose timing measurement. The bringup contract checks that the two
plugins are configured together on both maps.

Rollback
--------

The deployment snapshot is in `log/close_table_approach/`:
`nav2_before_halo_removal.yaml` and `before_hard_halo_runtime.json`.
Restore the former YAML and restart Nav2 to restore the original plugin pair.
Any pending goal is canceled before restart; no replacement goal is sent.
