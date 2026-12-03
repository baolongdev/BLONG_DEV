# Legacy Message-Code Migration

This table records the compatibility mapping currently implemented in
`backend/api/message_codes.py`. The legacy key remains accepted while frontend
and external consumers migrate to the semantic code.

| Legacy code family | New semantic prefix | Module/range | Status |
|---|---|---|---|
| `not_found`, `conflict`, `validation_error`, `timeout`, `service_unavailable`, `internal_error`, `request_failed` | `COMMON_*` | Common / 10xxx | Active compatibility |
| `motion_*`, `follow_start_failed`, `blocked_retries` | `LOCOMOTION_*` | Locomotion / 20xxx | Active compatibility |
| `plan_failed`, `invalid_distance`, `alignment_failed`, `*_inflation_*`, `footprint_update_failed` | `MAPPING_*` | Mapping / 22xxx | Active compatibility |
| `empty_script`, graph/edge/loop/variable codes, `already_running`, `step_*`, `script_*`, `stopped` | `SCRIPT_*` | Script / 30xxx | Active compatibility |
| gesture, arm engage/release, pose and IK codes | `ARM_*` | Arm / 40xxx | Active compatibility |
| Inspire/hand preset codes | `HAND_*` | Hand / 41xxx | Active compatibility |
| camera and detection codes | `CAMERA_*` / `FOUNDATIONPOSE_*` | Camera / 50xxx, 51xxx | Active compatibility |
| audio, mute and LiDAR-processing action codes | `AUDIO_*` / `MAPPING_*` | Audio / 60xxx, Mapping / 22xxx | Active compatibility |

The mapping is deliberately additive. Driver return dictionaries are not
renamed in this phase, so ROS/DDS/Unitree behavior is unchanged.

## Concrete mappings

| Old code / condition | New number | Display | Semantic code | Module | HTTP |
|---|---:|---|---|---|---:|
| `empty_script` | 30001 | E30001 | SCRIPT_EMPTY | SCRIPT | 400 |
| `blocks_after_stop` | 30002 | E30002 | SCRIPT_BLOCKS_AFTER_STOP | SCRIPT | 400 |
| `arm_release_required` | 30003 | E30003 | SCRIPT_ARM_RELEASE_REQUIRED | SCRIPT | 400 |
| `motion_busy` | 20001 | E20001 | LOCOMOTION_MOTION_BUSY | LOCOMOTION | 400 |
| `motion_timeout` | 20003 | E20003 | LOCOMOTION_MOTION_TIMEOUT | LOCOMOTION | 400 |
| `plan_failed` | 22001 | E22001 | MAPPING_PLAN_FAILED | MAPPING | 400 |
| `state revision conflict` | 11001 | E11001 | STATE_REVISION_CONFLICT | STATE | 409 |
| `costmap unavailable` | 21002 | E21002 | NAV2_COSTMAP_UNAVAILABLE | NAV2 | 400 |
| `camera_process_unreachable` | 50002 | E50002 | CAMERA_PROCESS_UNAVAILABLE | CAMERA | 503 |
| `audio_timeout` | 60003 | E60003 | AUDIO_TIMEOUT | AUDIO | 408 |

The complete one-to-one mapping remains authoritative in
`backend/api/message_codes.py`; add every newly migrated legacy key here before
removing its compatibility path.
