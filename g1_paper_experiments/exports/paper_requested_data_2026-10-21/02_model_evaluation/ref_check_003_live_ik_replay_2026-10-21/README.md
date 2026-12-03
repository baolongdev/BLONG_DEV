# Current-solver replay on ref_check_003

The script replays three representative FoundationPose frames from the 127 source-time-paired ref_check_003 observations through the checked-in `box_grip_ik.py` open-mode bimanual solver. `fp_ik_inputs.csv` includes paired-frame input matrices and timing. `ik_sanity_report.json` contains the result and gates.

All three frames reject both palm targets (roughly 313 mm left / 162 mm right position residual). This is a diagnostic, not a physical approach outcome: camera-to-body extrinsics remain provisional, body roll/pitch is assumed zero, joint feedback and Inspire contact frames are not validated, and collision/path checks are absent.

Re-run in the ROS environment with the included solver snapshot and `../../05_live_preflight/ref_check_003_analysis/source_time_pairs.csv`. The source bag is in `../../05_live_preflight/ref_check_003_bag/`; pass those extracted paths to the script. It only invokes offline numerical calculations and publishes no robot commands.
