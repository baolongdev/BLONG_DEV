# Camera-to-base calibration candidate for the G1 paper

`camera_body_calibration.py` captures the AprilTag-derived `camera_T_box` pose and combines it with a **separately surveyed** `base_footprint_T_box` pose. It fits `base_footprint_T_camera_color_optical_frame` and evaluates it on a held-out physical box placement. The program subscribes only; it sends no robot commands and does not publish TF.
Each captured pose is paired with `/dog_odom` by source timestamp (default maximum skew 50 ms); unmatched poses are rejected. Body orientation and height are retained in the CSV for review.

The existing numbers in `g1_box_alignment/config/alignment.yaml` and `g1_grasp_alignment/config/grasp_profiles.yaml` are provisional. A tag and FoundationPose using the same D435i do not independently establish the box location in the robot frame. The physical survey is the missing measurement.

## Survey and capture

Keep the robot, camera/head and box still. For each of **three different box placements**, measure the box center relative to `base_footprint`: X forward, Y left, Z up, and yaw around Z. The box must be level for this tool. Measure support height and add 72.5 mm for the box-center Z; record the uncertainty of that physical measurement. Mark the same head **and torso** posture ID across all placements. If the body posture changes, start a separate calibration.

Run the existing AprilTag reference node so `/experiment/reference/box_pose` publishes `PoseStamped` in `camera_color_optical_frame`. Use the robot's `scripts/env.sh`, which selects CycloneDDS and the G1 network interface; sourcing only `install/setup.bash` caused new subscribers to see at most one feedback sample in the 2026-10-21 probe.

In one terminal, from `/home/unitree/ACLAB_DEV/BLONG_DEV`:

```bash
source /home/unitree/unitreeg1_ws/scripts/env.sh
python3 g1_paper_experiments/experiment_contract_g1_2026-09-25/reference_setup/apriltag_reference_node.py \
  --config g1_paper_experiments/experiment_contract_g1_2026-09-25/reference_setup/reference_tag_box_front.yaml
```

With the measured values entered as shell variables, capture one setup in another terminal:

```bash
source /home/unitree/unitreeg1_ws/scripts/env.sh
python3 g1_paper_experiments/tools/camera_body_calibration.py capture \
  --setup-id CAL01 --head-posture-id FIXED_HEAD_BODY_01 \
  --base-box-x-m "$BOX_X_M" --base-box-y-m "$BOX_Y_M" \
  --base-box-z-m "$BOX_Z_M" --base-box-yaw-rad "$BOX_YAW_RAD" \
  --base-box-yaw-method surveyed_angle \
  --survey-uncertainty-mm "$SURVEY_UNCERTAINTY_MM" \
  --duration-s 10 \
  --output g1_paper_experiments/experiment_data_g1_2026-10-21/calibration/CAL01.csv
```

Repeat with `CAL02` and `CAL03`, using the surveyed pose for each placement. Frames from one placement are correlated; three physical placements are required by the fitter. Use `CAL03` as holdout:

```bash
python3 g1_paper_experiments/tools/camera_body_calibration.py fit \
  --input g1_paper_experiments/experiment_data_g1_2026-10-21/calibration/CAL01.csv \
          g1_paper_experiments/experiment_data_g1_2026-10-21/calibration/CAL02.csv \
          g1_paper_experiments/experiment_data_g1_2026-10-21/calibration/CAL03.csv \
  --holdout-setup CAL03 \
  --output-dir g1_paper_experiments/experiment_data_g1_2026-10-21/calibration/fit_001
```

If a tape measurement is corrected after capture, keep the original CSV and use `revise-survey` to write a versioned copy plus an audit JSON. It changes only the three declared box-center coordinates; the camera/odometry measurements and timestamps remain unchanged. Never silently edit the original sensor CSV.

The output contains `candidate_extrinsic.json` and per-frame `residuals.csv`. Its status remains `candidate_unvalidated` even with low residuals: the base-frame survey, tag-to-box geometry, body posture, palm frames and timestamp alignment still need checking. A fixed base-to-camera transform is valid only for the captured head/body posture; it must not be silently used during torso motion. Do not promote it to the canonical TF or authorize arm approach from this output alone.

The actual 2026-10-21 CAL01/CAL02/CAL03 attempt did **not** pass this gate: see `../experiment_data_g1_2026-10-21/calibration/CALIBRATION_REVIEW.md` and its audited v2 CSVs. The current equal-setup-weight diagnostic CAL03 translation residual was 31.56 mm median/p95 versus an operator-estimated ±10 mm tape uncertainty; the two training setup candidates differ by 133.21 mm. Box yaw was not independently surveyed. No deployed TF was changed.

The later `fit-points` subcommand fits camera translation from the surveyed 3D box centers after a setup-balanced orientation estimate, avoiding the large camera-origin shift caused by small planar-tag angle changes. A distinct CAL05 placement gave a 17.04 mm median / 17.29 mm p95 center residual when CAL02/CAL03 were training placements. The recorder was also fixed to wait for odometry timestamps to cross the pose timestamp before pairing; a new CAL05 repeat showed 5.07 ms median / 9.18 ms p95 pose–odometry skew. See `../experiment_data_g1_2026-10-21/calibration/CAL05_SPATIAL_HOLDOUT_REVIEW.md`. This is still a **candidate**, not a validated motion-authorizing extrinsic: box yaw was only visually aligned, the exact floor origin and palm frames remain unchecked, and no canonical camera TF was published.

The 2026-10-21 feedback probes are in `../experiment_data_g1_2026-10-21/b0_b4_feedback_probe_001/` and `../experiment_data_g1_2026-10-21/b0_b4_feedback_probe_002_cyclone/`. With the production CycloneDDS environment, the latter captured 70 sampled lowstate records and 86 odometry records in 10 s. Joint/body feedback is therefore available when the recording process uses the same middleware configuration. Joint-index mapping to named robot links and palm frames remains unverified.
